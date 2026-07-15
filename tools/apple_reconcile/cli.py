from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

import typer

from .api import AppleReconcileApi
from .csv_loader import load_reconcile_feed
from .tui import RunEntry, run_reconciliation_tui


def _parse_tx_ids(raw: str | None) -> set[int] | None:
    if raw is None:
        return None
    result: set[int] = set()
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        result.add(int(token))
    return result or None


def _parse_order_ids(raw: str | None) -> set[str] | None:
    if raw is None:
        return None
    result: set[str] = set()
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        result.add(token)
    return result or None


def _write_report(path: Path, entries: list[RunEntry]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "txn_id",
                "order_id",
                "action",
                "status",
                "message",
                "item_count",
                "candidate_count",
                "post_date",
                "receipt_date",
                "tx_amount",
                "split_sum",
                "category_id",
                "category_label",
                "day_delta",
                "line_category_plan",
            ]
        )
        for entry in entries:
            writer.writerow(
                [
                    "" if entry.txn_id is None else entry.txn_id,
                    entry.order_id,
                    entry.action,
                    entry.status,
                    entry.message,
                    entry.item_count,
                    entry.candidate_count,
                    entry.post_date,
                    entry.receipt_date,
                    "" if entry.tx_amount is None else str(entry.tx_amount),
                    "" if entry.split_sum is None else str(entry.split_sum),
                    "" if entry.category_id is None else entry.category_id,
                    "" if entry.category_label is None else entry.category_label,
                    "" if entry.day_delta is None else str(entry.day_delta),
                    "" if entry.line_category_plan is None else entry.line_category_plan,
                ]
            )


def main(
    base_url: str = typer.Option("http://localhost:7712", "--base-url", help="Backend API base URL"),
    feed_csv: Path = typer.Option(
        Path("backend/imports/apple/normalized/apple_reconcile_feed_v1.csv"),
        "--feed-csv",
        help="Normalized reconcile feed CSV.",
    ),
    report_dir: Path = typer.Option(
        Path("backend/imports/apple/reports"),
        "--report-dir",
        help="Directory for reconciliation run reports.",
    ),
    order_ids: str | None = typer.Option(
        None,
        "--order-ids",
        help="Optional comma-separated order IDs to process.",
    ),
    tx_ids: str | None = typer.Option(
        None,
        "--tx-ids",
        help="Optional comma-separated transaction IDs to allow as candidates.",
    ),
    match_window_days: int = typer.Option(
        3,
        "--match-window-days",
        min=0,
        help="Match window in days around receipt_date.",
    ),
    account: str | None = typer.Option(
        None,
        "--account",
        help="Optional account filter for ledger candidate search (e.g. credit).",
    ),
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Persist category/split changes. Default mode is dry-run.",
    ),
    no_curl: bool = typer.Option(False, "--no-curl", help="Do not print equivalent curl commands."),
) -> None:
    """Interactive Apple reconciliation + split TUI."""
    if not feed_csv.exists():
        typer.secho(f"Missing feed CSV: {feed_csv}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)

    try:
        only_order_ids = _parse_order_ids(order_ids)
        only_tx_ids = _parse_tx_ids(tx_ids)
    except ValueError as exc:
        typer.secho(f"Invalid filter values: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc

    try:
        orders = load_reconcile_feed(feed_csv, only_order_ids=only_order_ids)
    except Exception as exc:
        typer.secho(f"Failed loading feed CSV: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc

    if not orders:
        typer.echo("No orders to process.")
        raise typer.Exit(code=0)

    multi_item_orders = sum(1 for order in orders if len(order.lines) > 1)
    typer.echo(
        f"Loaded {len(orders)} orders from feed "
        f"(multi-item orders: {multi_item_orders})."
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_path = report_dir / f"apple_reconcile_run_{stamp}.csv"

    with AppleReconcileApi(base_url=base_url, emit_curl=not no_curl) as api:
        try:
            stats, entries = run_reconciliation_tui(
                api=api,
                orders=orders,
                report_path=report_path,
                apply=apply,
                tx_id_filter=only_tx_ids,
                match_window_days=match_window_days,
                account=account,
            )
        except Exception as exc:
            typer.secho(f"TUI run failed: {exc}", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1) from exc

    _write_report(report_path, entries)

    typer.echo("\nRun complete.")
    typer.echo(f"mode: {'APPLY' if apply else 'DRY RUN'}")
    typer.echo(f"report: {report_path}")
    typer.echo(f"processed orders: {stats.processed}")
    typer.echo(f"matched orders: {stats.matched}")
    typer.echo(f"single-item categorized: {stats.singles_applied}")
    typer.echo(f"bundle splits applied: {stats.bundles_applied}")
    typer.echo(f"no match: {stats.no_match}")
    typer.echo(f"blocked: {stats.blocked}")
    typer.echo(f"skipped: {stats.skipped}")
    typer.echo(f"errors: {stats.errors}")
    typer.echo(f"quit early: {stats.quit_early}")


if __name__ == "__main__":
    typer.run(main)
