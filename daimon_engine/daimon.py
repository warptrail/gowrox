#!/usr/bin/env python3
"""DaiMon_Engine Phase 1 (minimal)

Commands implemented:
- locate [mailboxes_path]
- init-db [--db daimondb.sqlite]
- ingest [mailboxes_path] [--db ...] [--dry-run]
"""

from __future__ import annotations

import argparse
import datetime as dt
import email
import hashlib
import mailbox
import os
import sqlite3
import sys
from email.message import Message
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path
import re
from typing import Iterable

from bs4 import BeautifulSoup

DEFAULT_DB = "daimondb.sqlite"
DEFAULT_MAILBOXES = "mailboxes"
PROGRESS_EVERY = 1000


def eprint(msg: str) -> None:
    print(msg, file=sys.stderr)


def locate_mbox_files(root: str | os.PathLike[str]) -> list[Path]:
    p = Path(root)
    if not p.exists():
        return []
    if p.is_file():
        return [p] if p.suffix.lower() == ".mbox" else []
    return sorted(x for x in p.rglob("*.mbox") if x.is_file())


def derive_mailbox_id(mbox_path: Path) -> str:
    parts = mbox_path.parts
    for idx, part in enumerate(parts):
        if part == "mailboxes" and idx + 1 < len(parts):
            return parts[idx + 1]
    return mbox_path.parent.name


def human_size(n: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(n)
    idx = 0
    while size >= 1024 and idx < len(units) - 1:
        size /= 1024.0
        idx += 1
    return f"{size:.1f}{units[idx]}"


def html_to_text(html: str) -> str:
    """Deterministic html->text normalization."""
    soup = BeautifulSoup(html or "", "html.parser")

    for tag in soup(["script", "style", "head", "meta", "title", "noscript"]):
        tag.decompose()

    for br in soup.find_all("br"):
        br.replace_with("\n")

    text = soup.get_text(separator="\n")
    text = text.replace("\xa0", " ")
    # collapse horizontal whitespace
    text = re.sub(r"[ \t\f\v]+", " ", text)
    # trim spaces around newlines
    text = re.sub(r" *\n *", "\n", text)
    # collapse excessive newlines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def decode_payload(part: Message) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        raw = part.get_payload()
        return raw if isinstance(raw, str) else ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def pick_body_text(msg: Message) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            if part.get_content_maintype() == "multipart":
                continue
            if part.get("Content-Disposition", "").lower().startswith("attachment"):
                continue
            text = decode_payload(part).strip()
            if not text:
                continue
            if ctype == "text/plain":
                plain_parts.append(text)
            elif ctype == "text/html":
                html_parts.append(text)
    else:
        ctype = msg.get_content_type()
        text = decode_payload(msg).strip()
        if ctype == "text/plain" and text:
            plain_parts.append(text)
        elif ctype == "text/html" and text:
            html_parts.append(text)

    if plain_parts:
        return "\n\n".join(plain_parts).strip()
    if html_parts:
        return html_to_text("\n".join(html_parts))
    return ""


def normalize_date_to_utc(date_raw: str | None) -> str | None:
    if not date_raw:
        return None
    try:
        d = parsedate_to_datetime(date_raw)
    except Exception:
        return None
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    else:
        d = d.astimezone(dt.timezone.utc)
    return d.isoformat().replace("+00:00", "Z")


def canonical_addresses(raw: str | None) -> str:
    if not raw:
        return ""
    addrs = [addr.lower().strip() for _, addr in getaddresses([raw]) if addr]
    return ", ".join(addrs)


def build_body_hash(subject: str, body_text: str, from_addr: str, date_utc: str | None) -> str:
    canon = "\n".join([subject or "", body_text or "", from_addr or "", date_utc or ""])
    return hashlib.sha256(canon.encode("utf-8", errors="replace")).hexdigest()


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY,
            mailbox_id TEXT NOT NULL,
            message_id TEXT,
            date_utc TEXT,
            from_addr TEXT,
            to_addrs TEXT,
            subject TEXT,
            body_text TEXT,
            body_hash TEXT NOT NULL,
            source_path TEXT,
            source_seq INTEGER,
            vendor_hint TEXT
        );

        CREATE UNIQUE INDEX IF NOT EXISTS ux_messages_mailbox_message_id_not_null
            ON messages(mailbox_id, message_id)
            WHERE message_id IS NOT NULL;

        CREATE UNIQUE INDEX IF NOT EXISTS ux_messages_mailbox_body_hash_when_no_message_id
            ON messages(mailbox_id, body_hash)
            WHERE message_id IS NULL;

        CREATE INDEX IF NOT EXISTS ix_messages_mailbox_id ON messages(mailbox_id);
        CREATE INDEX IF NOT EXISTS ix_messages_message_id ON messages(message_id);
        CREATE INDEX IF NOT EXISTS ix_messages_date_utc ON messages(date_utc);
        CREATE INDEX IF NOT EXISTS ix_messages_from_addr ON messages(from_addr);

        CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
            subject,
            from_addr,
            body_text,
            content='messages',
            content_rowid='id'
        );

        CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
            INSERT INTO messages_fts(rowid, subject, from_addr, body_text)
            VALUES (new.id, new.subject, new.from_addr, new.body_text);
        END;

        CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
            INSERT INTO messages_fts(messages_fts, rowid, subject, from_addr, body_text)
            VALUES('delete', old.id, old.subject, old.from_addr, old.body_text);
        END;

        CREATE TRIGGER IF NOT EXISTS messages_au AFTER UPDATE ON messages BEGIN
            INSERT INTO messages_fts(messages_fts, rowid, subject, from_addr, body_text)
            VALUES('delete', old.id, old.subject, old.from_addr, old.body_text);
            INSERT INTO messages_fts(rowid, subject, from_addr, body_text)
            VALUES (new.id, new.subject, new.from_addr, new.body_text);
        END;
        """
    )
    conn.commit()


def iter_messages_from_mbox(mbox_path: Path) -> Iterable[tuple[int, Message]]:
    mbox = mailbox.mbox(mbox_path, create=False)
    try:
        for seq, msg in enumerate(mbox, start=1):
            yield seq, msg
    finally:
        mbox.close()


def ingest(
    mailboxes_path: str,
    db_path: str,
    dry_run: bool,
    progress_every: int = PROGRESS_EVERY,
) -> int:
    mboxes = locate_mbox_files(mailboxes_path)
    if not mboxes:
        print(f"No .mbox files found under: {mailboxes_path}")
        return 1

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    init_db(conn)

    insert_sql = """
        INSERT INTO messages (
            mailbox_id, message_id, date_utc, from_addr, to_addrs, subject, body_text,
            body_hash, source_path, source_seq, vendor_hint
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
    """

    total_seen = 0
    inserted = 0
    deduped = 0

    for mbox_idx, mbox_path in enumerate(mboxes, start=1):
        mailbox_id = derive_mailbox_id(mbox_path)
        print(f"[{mbox_idx}/{len(mboxes)}] {mbox_path} (mailbox_id={mailbox_id})")

        for seq, msg in iter_messages_from_mbox(mbox_path):
            total_seen += 1
            message_id = (msg.get("Message-ID") or "").strip() or None
            date_utc = normalize_date_to_utc(msg.get("Date"))
            from_addr = canonical_addresses(msg.get("From"))
            to_addrs = canonical_addresses(msg.get("To"))
            subject = str(msg.get("Subject") or "").strip()
            body_text = pick_body_text(msg)
            body_hash = build_body_hash(subject, body_text, from_addr, date_utc)

            if not dry_run:
                try:
                    conn.execute(
                        insert_sql,
                        (
                            mailbox_id,
                            message_id,
                            date_utc,
                            from_addr,
                            to_addrs,
                            subject,
                            body_text,
                            body_hash,
                            str(mbox_path),
                            seq,
                        ),
                    )
                    inserted += 1
                except sqlite3.IntegrityError:
                    deduped += 1
            
            if total_seen % progress_every == 0:
                print(
                    f"Progress: seen={total_seen} inserted={inserted} deduped={deduped}"
                    + (" (dry-run)" if dry_run else "")
                )

        if not dry_run:
            conn.commit()

    conn.close()

    print("Summary:")
    print(f"  mbox_files={len(mboxes)}")
    print(f"  messages_seen={total_seen}")
    print(f"  messages_inserted={inserted}")
    print(f"  messages_deduped={deduped}")
    print(f"  dry_run={str(dry_run).lower()}")

    return 0


def cmd_locate(takeout_path: str) -> int:
    mboxes = locate_mbox_files(takeout_path)
    if not mboxes:
        print(f"No .mbox files found under: {takeout_path}")
        return 1

    total_bytes = 0
    for p in mboxes:
        mailbox_id = derive_mailbox_id(p)
        sz = p.stat().st_size
        total_bytes += sz
        print(f"{p}\t{sz} bytes ({human_size(sz)})\tmailbox_id={mailbox_id}")
    print(f"Found {len(mboxes)} mbox file(s), total {total_bytes} bytes ({human_size(total_bytes)})")
    return 0


def cmd_init_db(db_path: str) -> int:
    conn = sqlite3.connect(db_path)
    try:
        init_db(conn)
    finally:
        conn.close()
    print(f"Initialized database: {db_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DaiMon_Engine Phase 1 (minimal)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_locate = sub.add_parser("locate", help="Discover .mbox files")
    p_locate.add_argument("takeout_path", nargs="?", default=DEFAULT_MAILBOXES)

    p_init = sub.add_parser("init-db", help="Initialize SQLite schema + FTS")
    p_init.add_argument("--db", default=DEFAULT_DB)

    p_ingest = sub.add_parser("ingest", help="Ingest messages from .mbox files")
    p_ingest.add_argument("takeout_path", nargs="?", default=DEFAULT_MAILBOXES)
    p_ingest.add_argument("--db", default=DEFAULT_DB)
    p_ingest.add_argument("--dry-run", action="store_true", help="Parse and count only, no writes")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "locate":
        return cmd_locate(args.takeout_path)
    if args.command == "init-db":
        return cmd_init_db(args.db)
    if args.command == "ingest":
        return ingest(args.takeout_path, args.db, args.dry_run)

    eprint(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
