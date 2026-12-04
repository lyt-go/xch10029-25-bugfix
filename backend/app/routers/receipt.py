"""到账核验 / 银行凭证 / 工程实到恢复专用接口。

这些固定路径必须在 resource 的动态 /{module} 路由之前注册（见 routers/__init__.py）。
所有业务结果沿用全站契约：HTTP 200 + ``{ok, code, message, ...}``，
领域拦截（待核、归属不符、冲突、重复）通过 ok=false 与 code 表达，便于脚本与前端处理。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Query

from app.services.receipt_domain import receipt_domain

router = APIRouter(prefix="/api/fund-receipt", tags=["到账核验恢复"])


@router.get("/overview")
def receipt_overview(
    project: str | None = Query(default=None),
    engineering: str | None = Query(default=None),
) -> dict[str, Any]:
    """FN 项目维度总览：付款案件、三分桶（可用款/已核冲销/待补材料）与去重检查。"""
    return receipt_domain.overview(project=project or "", engineering=engineering or "")


@router.get("/cases")
def list_cases(
    project: str | None = Query(default=None),
    payment_no: str | None = Query(default=None),
    engineering: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    cases = receipt_domain._cases()  # noqa: SLF001 - 只读聚合，领域服务内无独立列表方法
    if project:
        cases = [c for c in cases if c.get("项目编号") == project]
    if payment_no:
        cases = [c for c in cases if c.get("付款单号") == payment_no]
    if engineering:
        from app.services.receipt_domain import normalize_engineering_ref
        ref = normalize_engineering_ref(engineering)
        cases = [c for c in cases if c.get("关联工程") == ref]
    if status:
        cases = [c for c in cases if c.get("案件状态") == status or c.get("核验状态") == status]
    return {"ok": True, "code": "CASE_LIST", "total": len(cases), "items": cases}


@router.post("/cases")
def register_case(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """登记一笔付款/到账登记单（BR-*）。无银行确认前案件保持待核。"""
    return receipt_domain.register_payment(payload)


@router.get("/cases/{payment_no}")
def get_case(payment_no: str) -> dict[str, Any]:
    detail = receipt_domain.case_detail(payment_no)
    if detail is None:
        return {"ok": False, "code": "CASE_NOT_FOUND",
                "message": f"付款单 {payment_no} 不存在"}
    return detail


@router.get("/by-voucher/{voucher_no}")
def get_by_voucher(voucher_no: str) -> dict[str, Any]:
    detail = receipt_domain.detail_by_voucher(voucher_no)
    if detail is None:
        return {"ok": False, "code": "VOUCHER_NOT_FOUND",
                "message": f"银行凭证 {voucher_no} 不存在"}
    return detail


@router.get("/vouchers/{voucher_no}")
def get_voucher(voucher_no: str) -> dict[str, Any]:
    found = receipt_domain.find_voucher(voucher_no)
    if found is None:
        return {"ok": False, "code": "VOUCHER_NOT_FOUND",
                "message": f"银行凭证 {voucher_no} 不存在"}
    case, voucher = found
    return {"ok": True, "code": "VOUCHER_FOUND", "voucher": voucher,
            "payment_no": case.get("付款单号"), "case": case}


@router.post("/vouchers")
def register_voucher(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """补登记银行凭证：到账回执（BK-208）或冲正凭证（BK-216，金额可缺省）。"""
    return receipt_domain.register_voucher(payload)


@router.post("/vouchers/{voucher_no}/verify")
def verify_voucher(voucher_no: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """银行实到核验：返回银行核对结果；支持 simulate_timeout 模拟回包超时。"""
    return receipt_domain.verify_voucher(voucher_no, payload)


@router.post("/settlements/confirm")
def confirm_settlement(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """工程确认实际结算：凭已核到账凭证，按凭证号幂等，签发/返回工程实到恢复凭据。"""
    return receipt_domain.confirm_settlement(payload)


@router.post("/settlements/recover")
def recover_settlement(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """用 RC/JS 恢复凭据（或银行凭证号/确认请求号）找回丢失回包对应的原结算。"""
    return receipt_domain.recover_settlement(payload)


@router.get("/settlements")
def list_settlements(
    project: str | None = Query(default=None),
    engineering: str | None = Query(default=None),
) -> dict[str, Any]:
    return receipt_domain.list_settlements(project=project or "", engineering=engineering or "")


@router.get("/engineering/{treat_ref}/receipts")
def engineering_receipts(treat_ref: str) -> dict[str, Any]:
    """工程治理到账详情：同一银行凭证视角的可用款/已核冲销/待补材料与去重汇总。"""
    return receipt_domain.engineering_receipts(treat_ref)


@router.post("/reset")
def reset_scenario(
    payload: dict[str, Any] = Body(default_factory=dict),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    """把 FN-902 场景数据集恢复为内置初始状态（演练/回归用）。

    mode=seed（默认）：完整事件链；mode=drill：回退到工程确认前的演练起点。
    也可在请求体中传 {"mode": "drill"}。
    """
    selected = mode or str(payload.get("mode") or "seed")
    return receipt_domain.reset_scenario(selected)
