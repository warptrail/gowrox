# init_classification.py
from __future__ import annotations

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db import SessionLocal, engine, Base
from models import Group, Category
from imports.schema_bootstrap import apply_schema_bootstrap


TAXONOMY: list[dict[str, object]] = [
    {"group": "Unclassified", "categories": [
        "Uncategorized",
        "Deleted Category",
        "Ambiguous",
        "Forgotten",
        "Needs review",
        "Unknown merchant",
        "Statement adjustment",
        "Data quality / parsing artifact",
    ]},

    {"group": "Income", "categories": [
        "Wages & salary",
        "Tips",
        "Bonus / commission",
        "Freelance / contract",
        "Side gig / platform income",
        "Interest earned",
        "Dividends",
        "stipend",
        "Rental income",
        "Emergency Support",
        "Sale of personal items",
        "Gifts received",
        "Tax refund",
        "Reimbursement received",
    ]},

    {"group": "Housing", "categories": [
        "Rent",
        "Mortgage principal",
        "Mortgage interest",
        "Home / renters insurance",
        "Property taxes",
        "HOA dues",
        "Security deposit",
        "Move-in / move-out fees",
        "Repairs & contractor labor",
        "Pest control",
        "Temporary lodging",
        "Storage unit",
        "PO box / mailbox rental",
    ]},

    {"group": "Utilities", "categories": [
        "Electricity",
        "Natural gas",
        "Water",
        "Trash / sewer",
        "Internet service",
        "Mobile service",
        "Home phone / VoIP",
        "Streaming internet bundle fees",
        "Utility deposits",
        "Utility late fees",
    ]},

    {"group": "Equipment", "categories": [
        "Computers & laptops",
        "Phones & tablets",
        "Peripherals",
        "Audio / video equipment",
        "Tools",
        "Instruments",
        "Camera gear",
        "Home office equipment",
        "Utility furniture",
        "Software subscriptions",
        "Software one-time purchases",
        "Cloud services / hosting",
        "Domain registration",
        "Repairs for equipment",
        "Extended warranties",
    ]},

    {"group": "Household", "categories": [
        "Furniture",
        "Cleaning supplies",
        "Paper goods & disposables",
        "Laundry supplies",
        "Hygiene & personal care products",
        "Light bulbs / batteries",
        "Small household consumables",
        "Kitchen consumables",
        "Home office consumables",
        "Basic home maintenance supplies",
        "Home goods / housewares",
        "Appliance parts",
        "Minor repairs",
        "Yard / garden consumables",
    ]},

    {"group": "Personal & Lifestyle", "categories": [
        "Clothing",
        "Shoes",
        "Accessories",
        "Haircut & Barber",
        "Cosmetics & skincare",
        "Personal care subscriptions",
        "Fitness memberships",
        "Hobbies & crafts",
        "Art / decor",
        "Jewelry",
        "Dating / social outings",
        "Professional dues",
        "Personal services",
    ]},

    {"group": "Entertainment", "categories": [
        "Music Streaming",
        "Video Streaming",
        "Video Games",
        "Novelty applications",
        "Books",
        "Board Games",
        "Movie tickets",
        "Physical Media – Film",
        "Physical Media - Music",
        "Concert Tickets",
        "Music Festivals",
        "Events & Venues",
        "Museums",
        "Theme parks",
        "Clubs & nightlife",
        "Recreational Rentals",
    ]},

    {"group": "Education", "categories": [
        "Tuition",
        "Courses",
        "Certifications",
        "Exam fees",
        "Workshops",
        "Tutoring",
        "Textbooks",
        "Study materials",
        "School supplies",
        "Training software",
        "Student fees",
    ]},

    {"group": "Food", "categories": [
        "Groceries",
        "Restaurants",
        "Fast food",
        "Coffee shops",
        "Delivery fees",
        "Meal kits",
        "Convenience stores",
        "Soda & energy drinks",
        "Alcohol",
        "Concessions",
    ]},

    {"group": "Health", "categories": [
        "Primary care",
        "Specialist care",
        "Dental",
        "Vision",
        "Mental health care",
        "Prescriptions",
        "Over-the-counter medicine",
        "Health insurance premiums",
        "Copays & deductibles",
        "Medical devices",
        "Labs & imaging",
        "Physical therapy",
    ]},

    {"group": "Transportation", "categories": [
        "Fuel",
        "Public transit fares",
        "Rideshare & taxi",
        "Parking",
        "Tolls",
        "Vehicle payment",
        "Vehicle insurance",
        "Registration & DMV",
        "Maintenance & repairs",
        "Tires",
        "Car wash",
        "Car rental",
        "Airfare",
        "Train & bus tickets",
    ]},

    {"group": "Debt", "categories": [
        "Credit card interest",
        "Credit card fees",
        "Loan payment",
        "Loan payment",
        "Student loan payment",
        "Student loan payment",
        "Personal loan",
        "Payday or cash advance fees",
        "Debt collection fees",
        "Balance transfer fees",
    ]},

    {"group": "Transfers & Savings", "categories": [
        "Internal bank transfer",
        "Credit card payment",
        "Opening balance / migration",
        "Brokerage transfer",
        "Emergency fund transfer",
        "Cash withdrawal",
        "Cash deposit",
        "Peer-to-peer transfer",
        "External bank transfer",
    ]},

    {"group": "Investments", "categories": [
        "Brokerage contribution",
        "Retirement contribution",
        "Stocks & funds purchase",
        "Cryptocurrency purchase",
        "Options & derivatives",
        "Investment fees",
        "Advisor fees",
        "Crypto network fees",
    ]},

    {"group": "Taxation", "categories": [
        "Federal income tax payment",
        "State income tax payment",
        "Local tax payment",
        "Estimated tax payment",
        "Self-employment tax",
        "Property tax payment",
        "Tax prep software / service",
        "Tax penalties & interest",
    ]},

    {"group": "Legal & Penalties", "categories": [
        "Parking tickets",
        "Traffic tickets",
        "Court costs",
        "Legal fees",
        "Settlements",
        "Bail & bond",
        "Compliance fees",
        "Government penalties",
        "Late fees",
        "Chargebacks & disputes",
    ]},
]

TRANSFER_CATEGORIES: set[tuple[str, str]] = {
    ("Transfers & Savings", "Internal bank transfer", "Opening balance / migration" ),
}


def is_transfer_category(group_name: str, cat_name: str) -> bool:
    return (group_name, cat_name) in TRANSFER_CATEGORIES


async def ensure_schema() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await apply_schema_bootstrap(engine)


async def get_or_create_group(session: AsyncSession, name: str, sort_order: int) -> tuple[Group, bool]:
    res = await session.execute(select(Group).where(Group.name == name))
    grp = res.scalar_one_or_none()
    if grp:
        # Only gently set order if still default
        if grp.sort_order == 0 and sort_order != 0:
            grp.sort_order = sort_order
        return grp, False

    grp = Group(name=name, sort_order=sort_order)
    session.add(grp)
    await session.flush()  # assigns grp.id
    return grp, True


async def get_or_create_category(
    session: AsyncSession,
    *,
    group_id: int,
    name: str,
    sort_order: int,
    is_transfer: bool,
    is_system: bool = False,
    is_locked: bool = False,
) -> tuple[Category, bool]:
    # Matches uq_categories_group_name (group_id, name)
    res = await session.execute(
        select(Category).where(
            Category.group_id == group_id,
            Category.name == name,
        )
    )
    cat = res.scalar_one_or_none()
    if cat:
        # Gentle nudges; avoid clobbering curated edits
        if cat.sort_order == 0 and sort_order != 0:
            cat.sort_order = sort_order
        if (not cat.is_transfer) and is_transfer:
            cat.is_transfer = True
        return cat, False

    cat = Category(
        group_id=group_id,
        name=name,
        sort_order=sort_order,
        is_transfer=is_transfer,
        is_system=is_system,
        is_locked=is_locked,
    )
    session.add(cat)
    return cat, True


async def init_classification() -> None:
    await ensure_schema()

    created_groups = 0
    created_categories = 0

    async with SessionLocal() as session:
        for g_idx, entry in enumerate(TAXONOMY, start=1):
            group_name = str(entry["group"])
            category_names = [str(x) for x in entry["categories"]]  # type: ignore[index]

            group, g_created = await get_or_create_group(session, group_name, sort_order=g_idx)
            if g_created:
                created_groups += 1

            for c_idx, cat_name in enumerate(category_names, start=1):
                is_sentinel = group_name == "Unclassified" and cat_name in {
                    "Uncategorized",
                    "Deleted Category",
                }
                is_transfer = is_transfer_category(group_name, cat_name)
                _, c_created = await get_or_create_category(
                    session,
                    group_id=group.id,
                    name=cat_name,
                    sort_order=c_idx,
                    is_transfer=is_transfer,
                    is_system=is_sentinel,
                    is_locked=is_sentinel,
                )
                if c_created:
                    created_categories += 1

        await session.commit()

    print(
        "init_classification: "
        f"created_groups={created_groups}, created_categories={created_categories} "
        "(idempotent)"
    )


if __name__ == "__main__":
    asyncio.run(init_classification())
