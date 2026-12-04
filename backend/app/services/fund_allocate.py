"""资金拨付领域服务：字段、状态和动作来自业务配置，到账登记接入银行实到核验。

修复后的状态机：
    待申请 → 已申请 → 已批准 → 待到账核验 → 已拨付 → 已使用

「到账登记」不再无条件把台账变成已拨付：
- 关联的银行凭证已经银行核对通过、实到金额可核 → 投影为已拨付，金额与状态一致；
- 没有银行实到核验（无已核凭证 / 无实到金额）→ 只进入「待到账核验」，
  由 fund_receipt 领域完成凭证登记、银行核对、冲正与工程结算恢复。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.receipt_domain import receipt_domain


class FundAllocateService(BaseModuleService):
    MODULE = "fund_allocate"
    ENTITY = "资金台账"
    OPERATION_TERM = "提交申请"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "项目名称", "资金来源", "申请金额", "批准金额", "到账金额", "经办人",
        "登记日期", "备注说明",
        # FN-902 到账核验链路的关联字段（原清单可回查钱款归属与同一银行凭证）
        "项目编号", "期次", "付款单号", "银行凭证号", "到账核验状态",
        "冲正凭证号", "恢复凭据号",
    ]
    REQUIRED_FIELDS = ["项目名称", "资金来源", "申请金额"]
    STATUS_ORDER = ["待申请", "已申请", "已批准", "待到账核验", "已拨付", "已使用"]
    # 通用动作的安全默认目标；到账登记的真实判定在 run_action 中按银行核验结果覆盖
    ACTION_RULES = {
        "提交申请": "已申请",
        "批准拨付": "已批准",
        "到账登记": "待到账核验",
        "使用登记": "已使用",
    }
    NEGATIVE_ACTIONS = []

    # 这些动作走到账核验领域（银行凭证 / 冲正 / 恢复凭据），不使用基类的无条件状态跳转
    RECEIPT_ACTIONS = {"到账登记", "银行核对"}

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str, bool]:
        if action in self.RECEIPT_ACTIONS:
            result = receipt_domain.fund_ledger_action(entry_id, action, values or {})
            entry = result.get("entry")
            return entry, result.get("message", ""), bool(result.get("ok"))
        return super().run_action(entry_id, action, values)
