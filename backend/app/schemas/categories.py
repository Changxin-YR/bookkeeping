from __future__ import annotations

from typing import Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from app.schemas.common import APIModel


FlowType = Literal["EXPENSE", "INCOME"]


class CategoryCreate(APIModel):
    parent_id: int | None = None
    name: StrictStr = Field(min_length=1, max_length=64)
    flow_type: FlowType
    sort_order: StrictInt = 0


class CategoryUpdate(APIModel):
    name: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    sort_order: StrictInt | None = None
    is_archived: StrictBool | None = None


class CategoryOut(APIModel):
    id: int
    parent_id: int | None
    level: int
    name: str
    flow_type: FlowType
    sort_order: int
    is_system: bool
    is_archived: bool
    has_transactions: bool
    children: list[CategoryOut] = Field(default_factory=list)


class CategoryListResponse(APIModel):
    items: list[CategoryOut]
