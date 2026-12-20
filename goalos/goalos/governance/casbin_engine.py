from __future__ import annotations

import logging
from pathlib import Path

from goalos.config import settings

log = logging.getLogger("goalos.casbin")


class CasbinGate:
    """OPA/Casbin-style policy gate (Harness §23 uses Casbin)."""

    def __init__(self) -> None:
        self._enforcer = None
        self._load()

    def _load(self) -> None:
        model = Path(settings.casbin_model_path)
        policy = Path(settings.casbin_policy_path)
        if not model.exists() or not policy.exists():
            log.warning("Casbin model/policy missing: %s %s", model, policy)
            return
        try:
            import casbin

            self._enforcer = casbin.Enforcer(str(model), str(policy))
            log.info("Casbin enforcer loaded")
        except Exception as exc:  # noqa: BLE001
            log.warning("Casbin load failed: %s", exc)
            self._enforcer = None

    def enforce(self, subject: str, obj: str, act: str = "call", risk: str = "low") -> bool | None:
        """
        Returns True/False when Casbin answers; None if Casbin unavailable
        (caller should fall through to risk engine).
        """
        if not self._enforcer:
            return None
        try:
            return bool(self._enforcer.enforce(subject, obj, act, risk))
        except TypeError:
            # model without risk arg
            return bool(self._enforcer.enforce(subject, obj, act))
        except Exception as exc:  # noqa: BLE001
            log.debug("casbin enforce error: %s", exc)
            return None


casbin_gate = CasbinGate()
