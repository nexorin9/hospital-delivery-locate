"""取数层公共契约：统一 adapter Protocol + 字段规范错误。"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..models import DeliveryOrder, SpaceTree
from .space_file import SpaceFetchIncomplete


@runtime_checkable
class SpaceAdapter(Protocol):
    def fetch(self) -> SpaceTree: ...


@runtime_checkable
class OrderAdapter(Protocol):
    def fetch(self) -> list[DeliveryOrder]: ...


REQUIRED_SPACE_FIELDS = ("code", "name", "parent_code", "level", "aliases", "status", "tree_version")


class SchemaFieldRenamed(Exception):
    """字段改名/缺失：显式报出缺失字段，不静默填默认值。"""

    def __init__(self, missing: list[str], source: str = ""):
        self.missing = missing
        self.source = source
        self.code = "SCHEMA_FIELD_RENAMED"
        super().__init__(
            f"{self.code}: {source} 字段规范不符，缺失字段 {'、'.join(missing)}"
        )


def check_space_fields(rows: list[dict], source: str = "") -> None:
    """校验首行字段规范；字段改名（如 code→location_code）显式报错。"""
    if not rows:
        raise SpaceFetchIncomplete(f"{source} 返回空数据，候选集不完整，拒绝跑批")
    header = set(rows[0].keys())
    missing = [f for f in REQUIRED_SPACE_FIELDS if f not in header]
    if missing:
        raise SchemaFieldRenamed(missing, source)
