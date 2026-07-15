from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class CategoryCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    sort_order: int | None = None
    is_transfer: bool = False


class CategoryRenameIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)


class CategoryMoveIn(BaseModel):
    group_id: int = Field(..., ge=1)
    sort_order: int | None = Field(default=None, ge=0)


class CategoryTransferFlagIn(BaseModel):
    is_transfer: bool


class CategoryOut(BaseModel):
    id: int
    group_id: int
    name: str
    sort_order: int
    is_transfer: bool
    created_at: datetime

class CategoryBriefOut(BaseModel):
    id: int
    name: str
    sort_order: int
    is_transfer: bool
    created_at: datetime

class GroupWithCategoriesOut(BaseModel):
    id: int
    name: str
    sort_order: int
    categories: list[CategoryBriefOut]


class TaxonomyCategoryOut(BaseModel):
    category_id: int
    category_name: str
    is_transfer: bool
    created_at: datetime


class TaxonomyGroupOut(BaseModel):
    group_id: int
    group_name: str
    category_count: int
    categories: list[TaxonomyCategoryOut]


class CategoryMutationOut(BaseModel):
    ok: bool = True
    message: str
    created: bool
    data: CategoryOut


class CategoryDeleteResultOut(BaseModel):
    category_id: int
    category_name: str
    reassigned_transactions: int
    reassigned_to_category_id: int


class CategoryDeleteMutationOut(BaseModel):
    ok: bool = True
    message: str
    data: CategoryDeleteResultOut
