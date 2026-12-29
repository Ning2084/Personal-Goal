"""默认支持的五类生活订阅 Goal（其他 Goal 类型默认不支持）。"""

from .catalog import (
    GOAL_KINDS,
    GoalKindProfile,
    get_profile,
    list_profiles,
    require_kind,
)

__all__ = [
    "GOAL_KINDS",
    "GoalKindProfile",
    "get_profile",
    "list_profiles",
    "require_kind",
]
