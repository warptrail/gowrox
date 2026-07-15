import os
import sqlite3
from pathlib import Path

DB_PATH = "daimondb.sqlite"
OUTPUT_DIR = Path("temp")
OUTPUT_FILE = OUTPUT_DIR / "problem_orders_dump.txt"

ORDER_IDS = [
    "MLJS61QV96",
    "MLJS9F7MTS",
    "MLJSLTF41T",
    "MLJSDB5QFM",
    "MLJSHLX3F6",
    "MLJSQZ9Y9T",
    "MLJMSKTS00",
    "MLJNHZGL83",
    "MLJNNHM870",
    "MLJNSSJFZL",
    "MLJQSXH7L9",
    "MLJQWVX269",
    "MLJS00MZB5",
    "MLJS34ZD41",
]


def ascii_box(text: str) -> str:
    padding = 4
    width = len(text) + padding
    top_bottom = "+" + "=" * width + "+"
    middle = f"|  {text}  |"
    return f"{top_bottom}\n{middle}\n{top_bottom}"


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    with OUTPUT_FILE.open("w", encoding="utf-8") as f:
        for order_id in ORDER_IDS:
            cur.execute(
                """
                SELECT body_text
                FROM messages
                WHERE body_text LIKE ?
                """,
                (f"%{order_id}%",),
            )

            row = cur.fetchone()

            divider = "\n" + "#" * 100 + "\n\n"

            f.write(divider)
            f.write(ascii_box(f"ORDER ID: {order_id}"))
            f.write("\n\n")

            if row and row[0]:
                f.write(row[0])
            else:
                f.write("[NO EMAIL FOUND FOR THIS ORDER ID]\n")

            f.write("\n\n")

    conn.close()
    print(f"\nDone. Output written to: {OUTPUT_FILE.resolve()}\n")


if __name__ == "__main__":
    main()
