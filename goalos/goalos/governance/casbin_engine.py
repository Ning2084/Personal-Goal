from __future__ import annotations

import logging
from pathlib import Path

from goalos.config import settings

log = logging.getLogger("goalos.casbin")


class CasbinGate:
    """验收：Casbin 为主策略引擎（Harness §23）。返回 allow / deny / ask。"""

    def __init__(self) -> None:
        self._enforcer = None
        self._load()

    def _load(self) -> None:
        model = Path(settings.casbin_model_path)
        policy = Path(settings.casbin_policy_path)
        if not model.exists() or not policy.exists():
            log.error("Casbin model/policy missing: %s %s", model, policy)
            return
        try:
            import casbin

            self._enforcer = casbin.Enforcer(str(model), str(policy))
            log.info("Casbin enforcer loaded")
        except Exception as exc:  # noqa: BLE001
            log.error("Casbin load failed: %s", exc)
            self._enforcer = None

    def decision(self, subject: str, obj: str, act: str = "call") -> str:
        """
        返回 allow | deny | ask。
        优先匹配 eft=ask 策略；再 enforce allow；否则 deny。
        """
        if not self._enforcer:
            raise RuntimeError("Casbin 未加载；验收要求 Casbin 为主策略")

        # 显式 ask 策略（含 mcp.* 通配由 keyMatch2 处理；ask 行需精确或通配查表）
        for rule in self._enforcer.get_policy():
            # rule: [sub, obj, act, eft]
            if len(rule) < 4:
                continue
            p_sub, p_obj, p_act, p_eft = rule[0], rule[1], rule[2], rule[3]
            if p_eft != "ask":
                continue
            if not self._role_match(subject, p_sub):
                continue
            if not self._obj_match(obj, p_obj):
                continue
            if p_act not in (act, "*"):
                continue
            return "ask"

        try:
            allowed = bool(self._enforcer.enforce(subject, obj, act))
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"Casbin enforce 失败: {exc}") from exc
        return "allow" if allowed else "deny"

    def _role_match(self, subject: str, policy_sub: str) -> bool:
        if subject == policy_sub:
            return True
        # g(subject, policy_sub)
        try:
            return bool(self._enforcer.has_grouping_policy(subject, policy_sub)) or bool(
                self._enforcer.get_roles_for_user(subject)
                and policy_sub in self._enforcer.get_roles_for_user(subject)
            )
        except Exception:  # noqa: BLE001
            roles = []
            try:
                roles = list(self._enforcer.get_implicit_roles_for_user(subject))
            except Exception:  # noqa: BLE001
                pass
            return policy_sub in roles or subject == policy_sub

    @staticmethod
    def _obj_match(obj: str, pattern: str) -> bool:
        if pattern == "*" or obj == pattern:
            return True
        if pattern.endswith(".*"):
            prefix = pattern[:-2]
            return obj.startswith(prefix)
        if pattern.endswith("*"):
            return obj.startswith(pattern[:-1])
        return False

    def enforce(self, subject: str, obj: str, act: str = "call", risk: str = "low") -> bool | None:
        """兼容旧接口：True=allow, False=deny。ask 视为需要审批 → 返回 False 并由上层读 decision。"""
        d = self.decision(subject, obj, act)
        if d == "allow":
            return True
        if d == "deny":
            return False
        return False  # ask → 上层应调用 decision()


casbin_gate = CasbinGate()
