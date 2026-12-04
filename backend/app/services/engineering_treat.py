"""工程治理领域服务：字段、状态和动作来自业务配置；到账确认接入工程实到恢复凭据。

工程侧不直接信任资金台账上的「到账金额」，而是读取 fund_receipt 领域的
恢复凭据视图：可用款（银行已核到账）、已核冲销（银行已核冲正）、待补材料
（金额未确认）三分，只有凭已核银行到账凭证的工程确认才计入实际工程结算，
且按银行凭证号幂等，重复确认 / 回包丢失都只结算一次。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.receipt_domain import receipt_domain


class EngineeringTreatService(BaseModuleService):
    MODULE = "engineering_treat"
    ENTITY = "治理工程"
    OPERATION_TERM = "批准立项"
    ACTION_HOLD = None
    LIST_FIELDS = ["关联隐患点", "工程类型", "承建单位", "工程进度", "投资金额", "监理单位", "开工日期", "备注说明", "项目编号"]
    REQUIRED_FIELDS = ["关联隐患点", "工程类型", "承建单位"]
    STATUS_ORDER = ["待立项", "施工中", "已竣工", "验收中", "已验收"]
    ACTION_RULES = {"批准立项": "施工中", "开工登记": "已竣工", "竣工登记": "验收中", "验收通过": "已验收"}
    NEGATIVE_ACTIONS = []

    RECEIPT_ACTIONS = {"工程确认结算", "恢复实到凭据"}

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str, bool]:
        if action in self.RECEIPT_ACTIONS:
            result = receipt_domain.engineering_action(entry_id, action, values or {})
            entry = result.get("entry")
            return entry, result.get("message", ""), bool(result.get("ok"))
        return super().run_action(entry_id, action, values)
