from __future__ import annotations

import asyncio

from sqlalchemy import func, select, text

from db import SessionLocal
from models import Tag


STAR_TREK_TAGS: list[str] = [
    "Federation",
    "Starfleet",
    "Klingon Empire",
    "Romulan Star Empire",
    "Borg Collective",
    "Ferengi Alliance",
    "Cardassian Union",
    "Dominion",
    "Section 31",
    "Prime Directive",
    "Warp Core",
    "Transporter",
    "Holodeck",
    "Replicator",
    "Red Shirt",
    "Temporal Anomaly",
    "Subspace Distortion",
    "Dilithium",
    "Tribble Incident",
    "Mirror Universe",
    "Omega Directive",
    "Captain’s Log",
    "Away Mission",
    "First Contact",
    "Neutral Zone",
]


async def seed_star_trek_tags() -> None:
    total_attempted = len(STAR_TREK_TAGS)

    async with SessionLocal() as session:
        before_count = (
            await session.execute(
                select(func.count(Tag.id)).where(Tag.name.in_(STAR_TREK_TAGS))
            )
        ).scalar_one()

        await session.execute(
            text(
                "INSERT OR IGNORE INTO tags (name, created_at) "
                "VALUES (:name, CURRENT_TIMESTAMP)"
            ),
            [{"name": name} for name in STAR_TREK_TAGS],
        )

        after_count = (
            await session.execute(
                select(func.count(Tag.id)).where(Tag.name.in_(STAR_TREK_TAGS))
            )
        ).scalar_one()

        await session.commit()

    inserted_count = int(after_count) - int(before_count)
    skipped_count = total_attempted - inserted_count

    print(f"total_attempted={total_attempted}")
    print(f"inserted_count={inserted_count}")
    print(f"skipped_count={skipped_count}")


async def main() -> None:
    await seed_star_trek_tags()


if __name__ == "__main__":
    asyncio.run(main())
