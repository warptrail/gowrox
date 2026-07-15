from __future__ import annotations

import asyncio

from db import Base, engine
from imports.init_classification import init_classification


async def reset_full_state() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await init_classification()
    print("reset_full_state: complete")


if __name__ == "__main__":
    asyncio.run(reset_full_state())
