#!/usr/bin/env python3
"""Export App Store receipt emails from SQLite to JSONL."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

DEFAULT_DB = "daimondb.sqlite"
DEFAULT_OUT = "exports/apple_emails.jsonl"
BODY_LIMIT = 20000
APPLE_STORE_PDF_COVER_RE = re.compile(
    r"^thank you for shopping at the apple store\.\s*to tell us about your experience,\s*click here$",
    re.IGNORECASE,
)
APPLE_ACCOUNT_TOPUP_MARKER = "money added to apple account"
RENEWS_LINE_RE = re.compile(r"^renews\s+[A-Za-z]{3,9}\s+\d{1,2},\s+\d{4}$", re.IGNORECASE)
EMAIL_LINE_RE = re.compile(r"^[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}$", re.IGNORECASE)
DEVICE_SUFFIX_RE = re.compile(r".*\(\d+\)$")
PRICE_LINE_RE = re.compile(
    r"^(?:(?:USD|EUR|GBP|CAD|AUD|JPY)\s*)?[$€£]\s*[0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})$",
    re.IGNORECASE,
)
SUBSCRIPTION_CONTEXT_RE = re.compile(
    r"(monthly|annual|yearly|weekly|daily|subscription|renews?)",
    re.IGNORECASE,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export App Store receipt emails to JSONL")
    parser.add_argument("--db", default=DEFAULT_DB, help="SQLite database path")
    parser.add_argument("--out", default=DEFAULT_OUT, help="Output JSONL path")
    parser.add_argument("--no-trim", action="store_true", help="Export original body_text without receipt trimming")
    return parser.parse_args()


def trim_apple_receipt_text(text: str) -> str:
    if not text:
        return ""

    raw_lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in raw_lines if line]
    if not lines:
        return ""

    cleaned = [line for line in lines if "report a problem" not in line.lower()]
    if not cleaned:
        return ""

    receipt_re = re.compile(r"^(apple\s+)?receipt\b", re.IGNORECASE)
    account_re = re.compile(r"^(apple account|apple id)\b", re.IGNORECASE)
    promo_re = re.compile(r"save 3%|apply and use in minutes|apple card", re.IGNORECASE)

    receipt_idx: int | None = next((i for i, line in enumerate(cleaned) if receipt_re.search(line)), None)
    account_idx: int | None = next((i for i, line in enumerate(cleaned) if account_re.search(line)), None)

    start_idx = 0
    if receipt_idx is not None and account_idx is not None and account_idx > receipt_idx:
        between = cleaned[receipt_idx:account_idx]
        if any(promo_re.search(line) for line in between):
            start_idx = account_idx
        else:
            start_idx = receipt_idx
    elif receipt_idx is not None:
        start_idx = receipt_idx
    elif account_idx is not None:
        start_idx = account_idx

    sliced = cleaned[start_idx:]
    if not sliced:
        return ""

    stop_patterns = [
        re.compile(r"^if you have any questions about your bill", re.IGNORECASE),
        re.compile(
            r"^you can turn off renewal receipts to stop getting emails each time your subscriptions renew",
            re.IGNORECASE,
        ),
        re.compile(r"^get help with subscriptions and purchases", re.IGNORECASE),
        re.compile(r"^save 3% on all your apple purchases", re.IGNORECASE),
        re.compile(r"^apple respects your privacy", re.IGNORECASE),
        re.compile(r"^privacy policy$", re.IGNORECASE),
        re.compile(r"^terms of sale", re.IGNORECASE),
        re.compile(r"^copyright", re.IGNORECASE),
        re.compile(r"^all rights reserved", re.IGNORECASE),
    ]

    end_idx: int | None = None
    for idx, line in enumerate(sliced):
        if any(pattern.search(line) for pattern in stop_patterns):
            end_idx = idx
            break

    if end_idx is not None:
        sliced = sliced[:end_idx]
    else:
        # Fallback for unseen templates: cut shortly after TOTAL.
        for idx, line in enumerate(sliced):
            if re.search(r"^total\b", line, re.IGNORECASE):
                sliced = sliced[: min(len(sliced), idx + 4)]
                break

    while sliced and not any(ch.isalnum() for ch in sliced[-1]):
        sliced.pop()

    return "\n".join(sliced)


def scrub_receipt_details(text: str) -> str:
    """Second-pass cleanup to remove non-financial/account details."""
    if not text:
        return ""

    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return ""

    address_patterns = (
        re.compile(r"^\d{1,6}\s+[A-Za-z0-9 .'-]+$"),
        re.compile(r"^[A-Za-z .'-]+,\s+[A-Z]{2}\s+\d{5}(?:-\d{4})?$", re.IGNORECASE),
    )

    cleaned: list[str] = []
    skip_next_email = False
    for idx, line in enumerate(lines):
        low = line.lower()
        normalized = re.sub(r"\s+", " ", low).strip()

        if EMAIL_LINE_RE.match(line):
            continue

        if normalized in {"united states", "usa"} or any(pattern.match(line) for pattern in address_patterns):
            continue

        if normalized == "subzero":
            continue

        if RENEWS_LINE_RE.match(line):
            continue

        # Drop device-name noise lines (e.g., "ZOGDOR (2)") when they appear in
        # renewal/subscription context immediately before a price line.
        if DEVICE_SUFFIX_RE.match(line):
            prev_line = lines[idx - 1] if idx > 0 else ""
            next_line = lines[idx + 1] if idx + 1 < len(lines) else ""
            if PRICE_LINE_RE.match(next_line) and SUBSCRIPTION_CONTEXT_RE.search(prev_line):
                continue

        if normalized.startswith("apple account") or normalized.startswith("apple id"):
            skip_next_email = True
            continue

        if skip_next_email and EMAIL_LINE_RE.match(line):
            skip_next_email = False
            continue
        skip_next_email = False

        cleaned.append(line)

    return "\n".join(cleaned)


def main() -> int:
    args = parse_args()
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row

    # One JSON object per selected row, ordered by date_utc.
    sql = """
        SELECT
            id,
            message_id,
            date_utc,
            mailbox_id,
            from_addr,
            subject,
            body_text
        FROM messages
        WHERE
            lower(subject) LIKE 'your receipt from apple%'
            AND lower(from_addr) LIKE '%email.apple.com%'
        ORDER BY date_utc
    """

    count = 0
    with out_path.open("w", encoding="utf-8") as f_out:
        for row in conn.execute(sql):
            body_text = str(row["body_text"] or "")
            if not args.no_trim:
                body_text = trim_apple_receipt_text(body_text)
                body_text = scrub_receipt_details(body_text)
            body_text = body_text[:BODY_LIMIT]

            # Skip Apple Store physical-product emails that only point to a PDF receipt.
            normalized_body = re.sub(r"\s+", " ", body_text).strip().lower()
            if APPLE_STORE_PDF_COVER_RE.match(normalized_body):
                continue
            if APPLE_ACCOUNT_TOPUP_MARKER in normalized_body:
                continue

            obj = {
                "id": row["id"],
                "message_id": row["message_id"],
                "date_utc": row["date_utc"],
                "mailbox_id": row["mailbox_id"],
                "from_addr": row["from_addr"],
                "subject": row["subject"],
                "body_text": body_text,
            }
            f_out.write(json.dumps(obj, ensure_ascii=False))
            f_out.write("\n")
            count += 1

    conn.close()

    print(f"rows_exported={count}")
    print(f"jsonl_path={out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
