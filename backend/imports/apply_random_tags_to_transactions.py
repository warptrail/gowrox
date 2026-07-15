from __future__ import annotations

import argparse
import asyncio
import random
from typing import Iterable

from sqlalchemy import text

from db import SessionLocal


TAG_WEIGHTS: dict[str, int] = {
    "Starfleet": 12,
    "Federation": 10,
    "Captain’s Log": 9,
    "Away Mission": 9,
    "Prime Directive": 8,
    "Warp Core": 7,
    "Holodeck": 7,
    "Transporter": 6,
    "Mirror Universe": 5,
    "Section 31": 4,
    "Borg Collective": 4,
    "Klingon Empire": 3,
    "Romulan Star Empire": 3,
    "Ferengi Alliance": 2,
    "Cardassian Union": 2,
    "Dominion": 2,
    "First Contact": 3,
    "Neutral Zone": 3,
    "Temporal Anomaly": 3,
    "Subspace Distortion": 2,
    "Dilithium": 2,
    "Tribble Incident": 1,
    "Red Shirt": 1,
    "Replicator": 2,
    "Omega Directive": 1,
}


def parse_bool(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "t", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "f", "no", "n", "off"}:
        return False
    raise argparse.ArgumentTypeError(f"Invalid boolean: {value!r}")


def choose_tag_count(rng: random.Random) -> int:
    roll = rng.random()
    if roll < 0.45:
        return 0
    if roll < 0.80:
        return 1
    if roll < 0.95:
        return rng.randint(2, 3)
    return rng.randint(4, 7)


def weighted_sample_without_replacement(
    items: list[int],
    weights: list[float],
    k: int,
    rng: random.Random,
) -> list[int]:
    if k <= 0:
        return []
    k = min(k, len(items))

    available_items = list(items)
    available_weights = list(weights)
    chosen: list[int] = []

    for _ in range(k):
        total_weight = sum(available_weights)
        if total_weight <= 0:
            break
        target = rng.uniform(0, total_weight)
        cumulative = 0.0
        chosen_index = 0
        for i, weight in enumerate(available_weights):
            cumulative += weight
            if cumulative >= target:
                chosen_index = i
                break
        chosen.append(available_items.pop(chosen_index))
        available_weights.pop(chosen_index)

    return chosen


def build_link_rows(
    transaction_ids: Iterable[int],
    tag_id_to_weight: dict[int, float],
    rng: random.Random,
    txn_fk_col: str,
) -> list[dict[str, int]]:
    tag_ids = list(tag_id_to_weight.keys())
    tag_weights = [tag_id_to_weight[tag_id] for tag_id in tag_ids]

    rows: list[dict[str, int]] = []
    for txn_id in transaction_ids:
        count = choose_tag_count(rng)
        selected = weighted_sample_without_replacement(tag_ids, tag_weights, count, rng)
        for tag_id in selected:
            rows.append({txn_fk_col: txn_id, "tag_id": tag_id})
    return rows


async def detect_transaction_fk_column(session) -> str:  # type: ignore[no-untyped-def]
    columns = (
        await session.execute(text("PRAGMA table_info(transaction_tags)"))
    ).all()
    column_names = {str(row[1]) for row in columns}
    if "txn_id" in column_names:
        return "txn_id"
    if "transaction_id" in column_names:
        return "transaction_id"
    raise RuntimeError("transaction_tags missing txn_id/transaction_id column")


async def apply_random_tags(*, seed: int, wipe: bool) -> None:
    rng = random.Random(seed)

    async with SessionLocal() as session:
        txn_fk_col = await detect_transaction_fk_column(session)

        tag_rows = (
            await session.execute(
                text("SELECT id, name FROM tags ORDER BY id ASC")
            )
        ).all()
        tx_rows = (
            await session.execute(
                text("SELECT id FROM transactions ORDER BY id ASC")
            )
        ).all()

        tag_count = len(tag_rows)
        tx_count = len(tx_rows)

        if wipe:
            await session.execute(text("DELETE FROM transaction_tags"))

        before_links = (
            await session.execute(text("SELECT COUNT(*) FROM transaction_tags"))
        ).scalar_one()

        if tag_count == 0 or tx_count == 0:
            await session.commit()
            print(f"tx_count={tx_count}")
            print(f"tag_count={tag_count}")
            print("links_attempted=0")
            print("links_inserted=0")
            print("skipped_existing=0")
            print(f"seed={seed}")
            print(f"wipe={str(wipe).lower()}")
            return

        tag_id_to_weight: dict[int, float] = {
            int(tag_id): float(TAG_WEIGHTS.get(str(name), 1))
            for tag_id, name in tag_rows
        }
        transaction_ids = [int(row[0]) for row in tx_rows]

        link_rows = build_link_rows(
            transaction_ids,
            tag_id_to_weight,
            rng,
            txn_fk_col,
        )
        links_attempted = len(link_rows)

        if link_rows:
            insert_sql = text(
                f"INSERT OR IGNORE INTO transaction_tags ({txn_fk_col}, tag_id, tagged_at) "
                "VALUES (:"
                f"{txn_fk_col}"
                ", :tag_id, CURRENT_TIMESTAMP)"
            )
            await session.execute(insert_sql, link_rows)

        after_links = (
            await session.execute(text("SELECT COUNT(*) FROM transaction_tags"))
        ).scalar_one()

        await session.commit()

    links_inserted = int(after_links) - int(before_links)
    skipped_existing = links_attempted - links_inserted

    print(f"tx_count={tx_count}")
    print(f"tag_count={tag_count}")
    print(f"links_attempted={links_attempted}")
    print(f"links_inserted={links_inserted}")
    print(f"skipped_existing={skipped_existing}")
    print(f"seed={seed}")
    print(f"wipe={str(wipe).lower()}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=1337)
    parser.add_argument("--wipe", type=parse_bool, default=False)
    args = parser.parse_args()

    await apply_random_tags(seed=args.seed, wipe=args.wipe)


if __name__ == "__main__":
    asyncio.run(main())
