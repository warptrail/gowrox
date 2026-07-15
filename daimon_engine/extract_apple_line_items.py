#!/usr/bin/env python3
"""Extract Apple receipt line items from exported JSONL emails."""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_IN = "exports/apple_emails.jsonl"
DEFAULT_OUT = "exports/apple_line_items.csv"

MONEY_RE = re.compile(
    r"(?:(USD|EUR|GBP|CAD|AUD|JPY)\s*([$€£])?|([$€£]))\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})|[0-9]+(?:\.[0-9]{2}))\b"
)
ORDER_ID_RE = re.compile(r"\bOrder\s+ID\s*:\s*([A-Z0-9\-]{6,30})\b", re.IGNORECASE)
DOC_NO_RE = re.compile(r"\bDocument(?:\s+No\.?)?\s*:\s*([A-Z0-9\-]{6,30})\b", re.IGNORECASE)
DATE_HEADER_RE = re.compile(r"\bDate\s*:\s*([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})\b", re.IGNORECASE)
RENEWAL_RE = re.compile(r"\bRenews?\s+([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})\b", re.IGNORECASE)
PAYMENT_RE = re.compile(
    r"\b(Visa|Mastercard|MasterCard|Amex|American Express|Discover|PayPal|Apple Pay|Apple Cash|Store Credit)\b",
    re.IGNORECASE,
)
PAYMENT_LABEL_RE = re.compile(r"^payment\s+method\b", re.IGNORECASE)
MASKED_CARD_RE = re.compile(r"\b(?:\*{2,}|\u2022{2,}|x{2,}).*\d{2,4}\b", re.IGNORECASE)
ORDER_ID_LABEL_RE = re.compile(r"^order\s+id\b", re.IGNORECASE)
DOC_NO_LABEL_RE = re.compile(r"^document(?:\s+no\.?)?\b", re.IGNORECASE)
DATE_LABEL_RE = re.compile(r"^date\b", re.IGNORECASE)
ORDER_ID_VALUE_RE = re.compile(r"\b(M[A-Z0-9\-]{5,30})\b")
DOC_NO_VALUE_RE = re.compile(r"\b((?=[A-Z0-9\-]{6,30}\b)(?=[A-Z0-9\-]*\d)[A-Z0-9\-]+)\b")
DATE_VALUE_RE = re.compile(r"\b([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})\b")
SUMMARY_AMOUNT_RE = re.compile(
    r"^(subtotal|tax|total|visa total|store credit total|account balance|apple cash)\b",
    re.IGNORECASE,
)
CARD_TOTAL_LABEL_RE = re.compile(
    r"^(visa|mastercard|master card|amex|american express|discover)\b.*\btotal\b",
    re.IGNORECASE,
)
STORE_CREDIT_TOTAL_LABEL_RE = re.compile(r"^store credit total\b", re.IGNORECASE)
PAYMENT_COMPONENT_RE = re.compile(
    r"^(visa|mastercard|master card|amex|american express|discover|paypal|apple pay|apple cash|store credit total|store credit|account balance)\b",
    re.IGNORECASE,
)
PAYMENT_METHOD_LINE_RE = re.compile(
    r"^(visa|mastercard|master card|amex|american express|discover|apple cash|account balance|store credit)\b",
    re.IGNORECASE,
)
SECTION_META_RE = re.compile(
    r"^(apple receipt|receipt|apple id|apple account|order id|document|date|billed to|billing and payment|app store|mac app store|apple books|subtotal|tax|total)\b",
    re.IGNORECASE,
)
DEVICE_HINT_RE = re.compile(
    r"(macbook|mac mini|macbook air|macbook pro|iphone|ipad|imac|ipod|watch|\(\d+\)$)",
    re.IGNORECASE,
)
LINE_DIVIDER_RE = re.compile(r"^-{4,}$")
CARD_WITH_LAST4_RE = re.compile(
    r"\b(visa|mastercard|master card|amex|american express|discover)\b[^\n]*?(\d{4})(?:\s*\((apple pay)\))?",
    re.IGNORECASE,
)

STOP_MARKERS = (
    "order id",
    "document no",
    "billing and payment",
    "subtotal",
    "tax",
    "total",
    "billed to",
    "questions?",
    "privacy",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract Apple receipt line items from JSONL")
    parser.add_argument("--in", dest="input_path", default=DEFAULT_IN, help="Input JSONL path")
    parser.add_argument("--out", default=DEFAULT_OUT, help="Output CSV path")
    return parser.parse_args()


def clean_line(line: str) -> str:
    line = html.unescape(line)
    line = line.replace("\u00a0", " ")
    line = re.sub(r"\s+", " ", line)
    return line.strip()


def parse_money(text: str) -> tuple[str | None, float | None]:
    m = MONEY_RE.search(text)
    if not m:
        return None, None
    code = (m.group(1) or "").upper() or None
    symbol = m.group(2) or m.group(3)
    amount = float(m.group(4).replace(",", ""))
    if code:
        return code, amount
    if symbol == "$":
        return "USD", amount
    if symbol == "€":
        return "EUR", amount
    if symbol == "£":
        return "GBP", amount
    return None, amount


def is_books_section_marker(text: str) -> bool:
    low = clean_line(text).lower()
    if low == "apple books":
        return True
    if low.startswith("apple books ") and "app store purchases" not in low:
        return True
    return False


def infer_product_type(text: str) -> str:
    low = text.lower()
    if is_books_section_marker(text):
        return "book"
    if re.fullmatch(r"(book|audiobook)", low):
        return "book"
    if (
        "apple tv" in low
        or "movie" in low
        or "film" in low
        or "movie rental" in low
        or "movie bundle" in low
    ):
        return "movie"
    if (
        "app store" in low
        or "mac app store" in low
        or "in-app purchase" in low
        or "subscription renewal" in low
        or "subscription" in low
        or "ios app" in low
        or "icloud" in low
        or "monthly" in low
        or "annual" in low
        or "yearly" in low
        or "weekly" in low
        or "daily" in low
        or re.search(r"\bapp\b", low)
    ):
        return "app"
    return ""


def normalize_product_type(product_type: str, product_name: str) -> str:
    if product_type in {"app", "book", "movie"}:
        return product_type
    inferred = infer_product_type(product_name)
    if inferred in {"app", "book", "movie"}:
        return inferred
    return "app"


def combine_book_title_author(title: str, author: str) -> str:
    if not title:
        return ""
    if not author:
        return title
    if title.endswith(f" - {author}"):
        return title
    return f"{title} - {author}"


def is_book_author_line(text: str) -> bool:
    low = text.lower()
    if not text or len(text) < 2:
        return False
    if infer_product_type(text):
        return False
    if looks_like_device_line(text):
        return False
    if SECTION_META_RE.search(text):
        return False
    if any(token in low for token in ("report a problem", "warptrail", "zogdor")):
        return False
    return True


def looks_like_subscription_detail(text: str) -> bool:
    low = text.lower()
    return bool(
        "automatic renewal" in low
        or "monthly" in low
        or "annual" in low
        or "yearly" in low
        or "weekly" in low
        or "daily" in low
        or " with " in low
    )


def is_renews_line(text: str) -> bool:
    return clean_line(text).lower().startswith("renews ")


def first_item_detail_line(lines: list[str]) -> str:
    for raw in lines:
        line = clean_line(raw)
        if not line:
            continue
        if is_renews_line(line):
            continue
        if looks_like_device_line(line):
            continue
        if SECTION_META_RE.search(line):
            continue
        if parse_money(line)[1] is not None:
            continue
        return line
    return ""


def guess_product_type_from_context(lines: list[str]) -> str:
    for line in lines:
        if is_books_section_marker(line):
            return "book"
        low = clean_line(line).lower()
        if "apple tv" in low:
            return "movie"
    for line in lines:
        inferred = infer_product_type(clean_line(line))
        if inferred:
            return inferred
    return "app"


def detect_product_type_in_lines(lines: list[str]) -> str:
    for line in lines:
        if is_books_section_marker(line):
            return "book"
        low = clean_line(line).lower()
        if "apple tv" in low:
            return "movie"
    for line in lines:
        inferred = infer_product_type(clean_line(line))
        if inferred in {"book", "movie"}:
            return inferred
    return ""


def looks_like_device_line(text: str) -> bool:
    low = text.lower()
    if "ryan's mac" in low or "ryan’s mac" in low:
        return True
    if DEVICE_HINT_RE.search(text):
        return True
    if re.fullmatch(r"[A-Z0-9][A-Z0-9 \-]{2,}", text) and len(text.split()) <= 3:
        return True
    return False


def parse_header_date(text: str) -> str | None:
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_receipt_date(body: str, date_utc: str | None) -> str:
    m = DATE_HEADER_RE.search(body)
    if m:
        parsed = parse_header_date(m.group(1))
        if parsed:
            return parsed
    return (date_utc or "")[:10]


def split_receipt_sections(lines: list[str]) -> tuple[list[str], list[str]]:
    totals_start_idx: int | None = None
    for idx, line in enumerate(lines):
        low = clean_line(line).lower()
        if low == "billing and payment" or re.match(r"^subtotal\b", low):
            totals_start_idx = idx
            break

    if totals_start_idx is None:
        return lines, lines
    return lines[:totals_start_idx], lines[totals_start_idx:]


def find_labeled_amount(lines: list[str], label: str) -> tuple[str | None, float | None]:
    label_lower = label.lower()
    for idx, line in enumerate(lines):
        low = line.lower()
        if label_lower == "total":
            if not re.match(r"^total\b", low):
                continue
        elif label_lower not in low:
            continue

        if label_lower in low:
            currency, amount = parse_money(line)
            if amount is not None:
                return currency, amount
            for nxt in lines[idx + 1 : idx + 4]:
                currency, amount = parse_money(nxt)
                if amount is not None:
                    return currency, amount
    return None, None


def extract_labeled_value(
    lines: list[str],
    label_re: re.Pattern[str],
    value_re: re.Pattern[str],
    body_inline_re: re.Pattern[str] | None = None,
) -> str:
    if body_inline_re is not None:
        blob = "\n".join(lines)
        inline = body_inline_re.search(blob)
        if inline:
            return inline.group(1).strip()

    for idx, line in enumerate(lines):
        current = clean_line(line)
        if not label_re.search(current):
            continue

        same_line = value_re.search(current)
        if same_line:
            return same_line.group(1).strip()

        for nxt in lines[idx + 1 : idx + 3]:
            candidate = clean_line(nxt)
            if not candidate:
                continue
            next_line = value_re.search(candidate)
            if next_line:
                return next_line.group(1).strip()
            if should_stop(candidate) or label_re.search(candidate):
                break

    return ""


def parse_receipt_date_from_lines(lines: list[str], fallback_date_utc: str | None) -> str:
    for idx, line in enumerate(lines):
        current = clean_line(line)
        if not DATE_LABEL_RE.search(current):
            continue

        same_line = DATE_VALUE_RE.search(current)
        if same_line:
            parsed = parse_header_date(same_line.group(1))
            if parsed:
                return parsed

        for nxt in lines[idx + 1 : idx + 3]:
            candidate = clean_line(nxt)
            if not candidate:
                continue
            match = DATE_VALUE_RE.search(candidate)
            if match:
                parsed = parse_header_date(match.group(1))
                if parsed:
                    return parsed
            if should_stop(candidate) or DATE_LABEL_RE.search(candidate):
                break

    return (fallback_date_utc or "")[:10]


def parse_payment_method(lines: list[str]) -> str:
    for idx, line in enumerate(lines):
        current = clean_line(line)
        if current.lower() == "apple cash":
            return "Apple Cash"
        if current.lower() == "account balance":
            return "Account Balance"

    components = collect_payment_components(lines)
    if components:
        ordered: list[str] = []
        for label, _, _ in components:
            cleaned = clean_line(label)
            if cleaned and cleaned not in ordered:
                ordered.append(cleaned)
        if ordered:
            return " + ".join(ordered)

    for idx, line in enumerate(lines):
        current = clean_line(line)
        if PAYMENT_LABEL_RE.search(current):
            for nxt in lines[idx + 1 : idx + 4]:
                candidate = clean_line(nxt)
                if not candidate:
                    continue
                if PAYMENT_COMPONENT_RE.search(candidate) or PAYMENT_METHOD_LINE_RE.search(candidate) or MASKED_CARD_RE.search(candidate):
                    return candidate
            if ":" in current:
                tail = current.split(":", 1)[1].strip()
                if tail:
                    return tail

    for idx, line in enumerate(lines):
        if clean_line(line).lower() == "billed to":
            for nxt in lines[idx + 1 : idx + 6]:
                candidate = clean_line(nxt)
                if not candidate:
                    continue
                if PAYMENT_COMPONENT_RE.search(candidate) or PAYMENT_METHOD_LINE_RE.search(candidate) or MASKED_CARD_RE.search(candidate):
                    return candidate
    for line in lines:
        candidate = clean_line(line)
        if PAYMENT_COMPONENT_RE.search(candidate) or PAYMENT_METHOD_LINE_RE.search(candidate) or MASKED_CARD_RE.search(candidate):
            return candidate
    return ""


def extract_card_payment_hint(lines: list[str]) -> str:
    for raw in lines:
        line = clean_line(raw)
        match = CARD_WITH_LAST4_RE.search(line)
        if not match:
            continue
        brand = match.group(1).strip().title()
        if brand == "Master card":
            brand = "MasterCard"
        last4 = match.group(2)
        apple_pay = bool(match.group(3))
        suffix = " (Apple Pay)" if apple_pay else ""
        return f"{brand} .... {last4}{suffix}"
    return ""


def enrich_payment_method(payment_method: str, totals_lines: list[str], all_lines: list[str]) -> str:
    method = clean_line(payment_method)
    card_hint = extract_card_payment_hint(totals_lines) or extract_card_payment_hint(all_lines)

    if not method and card_hint:
        return card_hint

    if "Visa Total + Store Credit Total" in method and card_hint.lower().startswith("visa "):
        return method.replace("Visa Total", f"{card_hint} Total")
    if "MasterCard Total + Store Credit Total" in method and card_hint.lower().startswith("mastercard "):
        return method.replace("MasterCard Total", f"{card_hint} Total")
    if "Amex Total + Store Credit Total" in method and card_hint.lower().startswith("amex "):
        return method.replace("Amex Total", f"{card_hint} Total")

    if method in {"Visa Total", "MasterCard Total", "Amex Total"} and card_hint:
        return f"{card_hint} Total"

    return method


def looks_like_payment_method(text: str) -> bool:
    candidate = clean_line(text)
    if not candidate:
        return False
    if candidate.lower() in {"apple cash", "account balance"}:
        return True
    if PAYMENT_COMPONENT_RE.search(candidate) or PAYMENT_METHOD_LINE_RE.search(candidate):
        return True
    if MASKED_CARD_RE.search(candidate):
        return True
    if re.search(r"\btotal\b", candidate, re.IGNORECASE) and re.search(
        r"\b(visa|mastercard|master card|amex|american express|discover|store credit)\b",
        candidate,
        re.IGNORECASE,
    ):
        return True
    return False


def fallback_item_name_from_section(item_lines: list[str]) -> str:
    for idx, raw in enumerate(item_lines):
        line = clean_line(raw)
        if not line:
            continue
        if not is_item_amount_line(line):
            continue
        match = MONEY_RE.search(line)
        if not match:
            continue
        product_name = line[: match.start()].strip(" -:\t")
        if not product_name:
            continue
        if idx + 1 < len(item_lines):
            next_line = clean_line(item_lines[idx + 1])
            if next_line and looks_like_subscription_detail(next_line):
                product_name = f"{product_name} - {next_line}"
        return product_name
    return ""


def collect_payment_components(lines: list[str]) -> list[tuple[str, str | None, float]]:
    components: list[tuple[str, str | None, float]] = []
    seen: set[tuple[str, float]] = set()

    for idx, raw in enumerate(lines):
        label = clean_line(raw)
        if not label:
            continue
        if not (
            PAYMENT_COMPONENT_RE.search(label)
            or PAYMENT_METHOD_LINE_RE.search(label)
            or MASKED_CARD_RE.search(label)
        ):
            continue

        currency, amount = parse_money(label)
        if amount is None:
            for nxt in lines[idx + 1 : idx + 4]:
                candidate = clean_line(nxt)
                if not candidate:
                    continue
                currency, amount = parse_money(candidate)
                if amount is not None:
                    break
                if SUMMARY_AMOUNT_RE.search(candidate) and PAYMENT_COMPONENT_RE.search(candidate):
                    break

        if amount is None:
            continue

        label_norm = MONEY_RE.sub("", label).strip(" -:\t")
        key = (label_norm.lower(), round(amount, 2))
        if key in seen:
            continue
        seen.add(key)
        components.append((label_norm or label, currency, amount))

    return components


def find_payment_amount(lines: list[str]) -> tuple[str | None, float | None]:
    components = collect_payment_components(lines)
    if not components:
        return None, None

    total = 0.0
    currency: str | None = None
    for _, curr, amount in components:
        total += amount
        if currency is None and curr:
            currency = curr

    return currency, round(total, 2)


def find_split_totals(lines: list[str]) -> tuple[float | None, float | None]:
    card_total: float | None = None
    store_credit_total: float | None = None

    for idx, raw in enumerate(lines):
        line = clean_line(raw)
        if not line:
            continue

        if CARD_TOTAL_LABEL_RE.search(line):
            _, amount = parse_money(line)
            if amount is None:
                for nxt in lines[idx + 1 : idx + 4]:
                    candidate = clean_line(nxt)
                    if not candidate:
                        continue
                    _, amount = parse_money(candidate)
                    if amount is not None:
                        break
            if amount is not None:
                card_total = amount

        if STORE_CREDIT_TOTAL_LABEL_RE.search(line):
            _, amount = parse_money(line)
            if amount is None:
                for nxt in lines[idx + 1 : idx + 4]:
                    candidate = clean_line(nxt)
                    if not candidate:
                        continue
                    _, amount = parse_money(candidate)
                    if amount is not None:
                        break
            if amount is not None:
                store_credit_total = amount

    return card_total, store_credit_total


def split_total_mismatch(
    final_charge: float | None,
    card_total: float | None,
    store_credit_total: float | None,
) -> bool:
    if final_charge is None or card_total is None or store_credit_total is None:
        return False
    return abs(final_charge - (card_total + store_credit_total)) > 0.02


def parse_item_row_with_amount(line: str) -> tuple[str, str, str]:
    match = MONEY_RE.search(line)
    if not match:
        return "", "", ""

    left = line[: match.start()].strip(" -:\t")
    if not left:
        return "", "", ""

    columns = [part.strip(" -:\t") for part in re.split(r"\s{2,}", left) if part.strip()]
    if not columns:
        return "", "", ""

    product_name = columns[0]
    developer = ""
    product_type = infer_product_type(left)

    for column in columns[1:]:
        inferred = infer_product_type(column)
        if inferred and not product_type:
            product_type = inferred
            continue
        if not developer and not looks_like_device_line(column) and not inferred:
            developer = column

    return product_name, product_type, developer


def backfill_item_context(lines: list[str], amount_idx: int) -> tuple[str, str, str]:
    # Returns: product_name, product_type, developer
    context: list[str] = []
    for back in range(amount_idx - 1, max(-1, amount_idx - 9), -1):
        line = clean_line(lines[back])
        if not line:
            continue
        if LINE_DIVIDER_RE.match(line):
            continue
        if parse_money(line)[1] is not None:
            break
        if SECTION_META_RE.search(line):
            if context:
                break
            continue
        if SUMMARY_AMOUNT_RE.search(line):
            break
        context.append(line)

    context.reverse()
    if not context:
        return "", "", ""

    product_type = ""
    developer = ""
    name_candidates: list[str] = []

    for line in context:
        low = line.lower()
        if RENEWAL_RE.search(line):
            continue

        inferred = infer_product_type(line)
        if inferred and not product_type:
            product_type = inferred

        if inferred and re.fullmatch(
            r"(monthly|yearly|annual|weekly|daily|subscription|subscription renewal|app|book|ios app|in-app purchase|movie)",
            low,
        ):
            continue

        if looks_like_device_line(line):
            continue
        if is_renews_line(line):
            continue
        if line in {"In-App Purchase", "iOS App", "App", "Book", "Movie", "Movie Rental", "Movie Bundle"}:
            continue
        if SECTION_META_RE.search(line):
            continue
        name_candidates.append(line)

    product_name = ""
    if not product_type:
        product_type = guess_product_type_from_context(context)
    if len(name_candidates) >= 2:
        first = name_candidates[0]
        second = name_candidates[1]
        if product_type == "book":
            author = second if is_book_author_line(second) else ""
            product_name = combine_book_title_author(first, author)
        elif product_type == "app" and (
            "icloud" in first.lower()
            or "apple music" in first.lower()
            or "apple arcade" in first.lower()
            or looks_like_subscription_detail(second)
        ):
            product_name = f"{first} - {second}"
        else:
            product_name = first
    elif name_candidates:
        product_name = name_candidates[0]

    if len(name_candidates) >= 3:
        for line in name_candidates[2:]:
            if looks_like_device_line(line):
                continue
            if infer_product_type(line):
                continue
            if re.search(r"\((monthly|annual|yearly|weekly|daily)\)", line, re.IGNORECASE):
                continue
            if product_type == "book" and is_book_author_line(line):
                product_name = combine_book_title_author(product_name, line)
                break
            if line and product_type not in {"app", "book", "movie"}:
                developer = line
                break

    return product_name, normalize_product_type(product_type, product_name), developer


def is_receipt_candidate(subject: str, body: str) -> bool:
    low_subject = subject.lower()
    low_body = body.lower()
    if "receipt" in low_subject and ("order id" in low_body or "apple account" in low_body or "apple id" in low_body):
        return True
    return "receipt" in low_body and ("app store" in low_body or "total" in low_body)


def should_stop(line: str) -> bool:
    low = line.lower()
    return any(marker in low for marker in STOP_MARKERS)


def is_item_amount_line(line: str) -> bool:
    _, amount = parse_money(line)
    if amount is None:
        return False
    if SUMMARY_AMOUNT_RE.search(line):
        return False
    if PAYMENT_COMPONENT_RE.search(line):
        return False
    if PAYMENT_METHOD_LINE_RE.search(line) or MASKED_CARD_RE.search(line):
        return False
    if SECTION_META_RE.search(line):
        return False
    return True


def previous_nonempty_line(lines: list[str], idx: int) -> str:
    for pos in range(idx - 1, -1, -1):
        candidate = clean_line(lines[pos])
        if candidate:
            return candidate
    return ""


def extract_line_items(lines: list[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for idx, raw in enumerate(lines):
        line = clean_line(raw)
        if not line or not is_item_amount_line(line):
            continue

        currency, amount = parse_money(line)
        if amount is None:
            continue

        # Avoid counting summary/payment amounts where label is on the previous line.
        if MONEY_RE.fullmatch(line):
            prev = previous_nonempty_line(lines, idx)
            if prev and (SUMMARY_AMOUNT_RE.search(prev) or PAYMENT_COMPONENT_RE.search(prev)):
                continue

        row_product, row_product_type, row_developer = parse_item_row_with_amount(line)
        ctx_product, ctx_product_type, ctx_developer = backfill_item_context(lines, idx)

        product_name = row_product or ctx_product
        product_type = row_product_type or ctx_product_type
        developer = row_developer or ctx_developer

        forward_context: list[str] = []
        for fwd in range(idx + 1, min(len(lines), idx + 8)):
            candidate = clean_line(lines[fwd])
            if not candidate:
                continue
            if parse_money(candidate)[1] is not None:
                break
            if SUMMARY_AMOUNT_RE.search(candidate) or PAYMENT_COMPONENT_RE.search(candidate):
                break
            if SECTION_META_RE.search(candidate):
                break
            forward_context.append(candidate)

        forward_type = detect_product_type_in_lines(forward_context)
        if forward_type in {"book", "movie"}:
            product_type = forward_type

        product_type = normalize_product_type(product_type, product_name)

        if product_type in {"app", "movie"}:
            developer = ""
        detail_line = first_item_detail_line(forward_context)
        if detail_line and product_type == "app":
            # Many subscription receipts split title and plan across two lines.
            if looks_like_subscription_detail(detail_line):
                if not product_name or product_name.lower().startswith("soundcloud:"):
                    product_name = detail_line
                elif detail_line.lower() not in product_name.lower():
                    product_name = f"{product_name} - {detail_line}"
            elif not product_name:
                product_name = detail_line
        if product_type == "book" and developer:
            product_name = combine_book_title_author(product_name, developer)
            developer = ""
        if product_type == "book":
            for candidate in forward_context:
                if is_book_author_line(candidate):
                    product_name = combine_book_title_author(product_name, candidate)
                    break

        if not product_name:
            continue

        items.append(
            {
                "product_name": product_name,
                "product_type": product_type,
                "developer": developer,
                "line_amount": amount,
                "currency": currency or "",
            }
        )

    return items


def confidence_score(
    order_id: str,
    document_no: str,
    final_charge: float | None,
    item: dict[str, Any],
    split_total_is_mismatch: bool = False,
) -> float:
    score = 0.2
    if order_id:
        score += 0.2
    if document_no:
        score += 0.1
    if final_charge is not None:
        score += 0.1
    if item.get("product_name"):
        score += 0.2
    if item.get("line_amount") is not None:
        score += 0.15
    if item.get("product_type"):
        score += 0.1
    if item.get("developer"):
        score += 0.05
    if split_total_is_mismatch:
        score -= 0.1
    return round(min(score, 1.0), 3)


def money_to_str(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:.2f}"


def main() -> int:
    args = parse_args()
    in_path = Path(args.input_path)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "receipt_date",
        "order_id",
        "document_no",
        "product_name",
        "product_type",
        "developer",
        "line_amount",
        "currency",
        "subtotal",
        "tax",
        "final_charge",
        "card_total",
        "store_credit_total",
        "payment_method",
        "message_id",
        "mailbox_id",
        "subject",
        "confidence",
    ]

    total_emails = 0
    receipt_candidates = 0
    rows_written = 0

    with in_path.open("r", encoding="utf-8") as f_in, out_path.open("w", encoding="utf-8", newline="") as f_out:
        writer = csv.DictWriter(f_out, fieldnames=fieldnames)
        writer.writeheader()

        for raw in f_in:
            raw = raw.strip()
            if not raw:
                continue
            total_emails += 1
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue

            subject = str(obj.get("subject") or "")
            body = str(obj.get("body_text") or "")
            if not is_receipt_candidate(subject, body):
                continue
            receipt_candidates += 1

            lines = [clean_line(line) for line in body.splitlines()]
            lines = [line for line in lines if line]
            item_lines, totals_lines = split_receipt_sections(lines)

            order_id = extract_labeled_value(lines, ORDER_ID_LABEL_RE, ORDER_ID_VALUE_RE, ORDER_ID_RE)
            document_no = extract_labeled_value(lines, DOC_NO_LABEL_RE, DOC_NO_VALUE_RE, DOC_NO_RE)
            receipt_date = parse_receipt_date_from_lines(lines, obj.get("date_utc")) or parse_receipt_date(
                body, obj.get("date_utc")
            )

            subtotal_currency, subtotal = find_labeled_amount(totals_lines, "subtotal")
            tax_currency, tax = find_labeled_amount(totals_lines, "tax")
            total_currency, final_charge = find_labeled_amount(totals_lines, "total")
            payment_method = parse_payment_method(totals_lines)
            if not payment_method:
                payment_method = parse_payment_method(lines)
            payment_method = enrich_payment_method(payment_method, totals_lines, lines)
            if not looks_like_payment_method(payment_method):
                payment_method = extract_card_payment_hint(totals_lines) or extract_card_payment_hint(lines) or ""
            payment_currency, payment_amount = find_payment_amount(totals_lines)
            card_total, store_credit_total = find_split_totals(totals_lines)
            if final_charge is None and payment_amount is not None:
                final_charge = payment_amount
                if total_currency is None:
                    total_currency = payment_currency
            split_total_is_mismatch = split_total_mismatch(final_charge, card_total, store_credit_total)

            default_currency = subtotal_currency or tax_currency or total_currency or payment_currency or ""
            items = extract_line_items(item_lines)
            if not items:
                fallback_name = fallback_item_name_from_section(item_lines)
                items = [
                    {
                        "product_name": fallback_name,
                        "product_type": "app",
                        "developer": "",
                        "line_amount": None,
                        "currency": default_currency,
                    }
                ]

            for item in items:
                row = {
                    "receipt_date": receipt_date,
                    "order_id": order_id,
                    "document_no": document_no,
                    "product_name": item.get("product_name") or "",
                    "product_type": item.get("product_type") or "app",
                    "developer": item.get("developer") or "",
                    "line_amount": money_to_str(item.get("line_amount")),
                    "currency": item.get("currency") or default_currency,
                    "subtotal": money_to_str(subtotal),
                    "tax": money_to_str(tax),
                    "final_charge": money_to_str(final_charge),
                    "card_total": money_to_str(card_total),
                    "store_credit_total": money_to_str(store_credit_total),
                    "payment_method": payment_method,
                    "message_id": str(obj.get("message_id") or ""),
                    "mailbox_id": str(obj.get("mailbox_id") or ""),
                    "subject": subject,
                    "confidence": f"{confidence_score(order_id, document_no, final_charge, item, split_total_is_mismatch):.3f}",
                }
                writer.writerow(row)
                rows_written += 1

    print(f"total_emails={total_emails}")
    print(f"receipt_candidates={receipt_candidates}")
    print(f"line_item_rows={rows_written}")
    print(f"csv_path={out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
