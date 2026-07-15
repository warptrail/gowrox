from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field


TagId = Annotated[int, Field(ge=1)]


class TagOut(BaseModel):
    id: int
    name: str
    monster_quantity: int | None = None


class TagCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


class TagRenameIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


class TagDeleteOut(BaseModel):
    deleted: bool = True
    tag_id: int


class TransactionTagMutationIn(BaseModel):
    tag_ids: list[TagId] | None = None
    tag_names: list[str] | None = None
    create_missing: bool = True
    monster_quantity: int | None = Field(default=None, ge=1)


class TransactionTagsOut(BaseModel):
    transaction_id: int
    tags: list[TagOut]


class TransactionTagByNameIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    monster_quantity: int | None = Field(default=None, ge=1)


class TransactionTagByNameOut(BaseModel):
    transaction_id: int
    tag: TagOut
    created: bool
    attached: bool
    tags: list[TagOut]


class TransactionTagByNamesIn(BaseModel):
    names: list[str]
    monster_quantity: int | None = Field(default=None, ge=1)


class TransactionTagByNamesResultOut(BaseModel):
    input: str
    name: str
    tag: TagOut
    created: bool
    attached: bool


class TransactionTagByNamesOut(BaseModel):
    transaction_id: int
    results: list[TransactionTagByNamesResultOut]
    tags: list[TagOut]


class TagRenameOut(BaseModel):
    merged: bool
    from_tag_id: int | None = None
    to_tag_id: int | None = None
    tag: TagOut
