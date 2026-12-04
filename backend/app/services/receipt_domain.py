"""到账核验与工程实到恢复领域服务。

修复要点（对应 FN-902 / BR-431 / BK-208 / BK-216 事件链）：

1. 到账登记不再仅凭「登记动作」把资金台账变成已拨付；只有银行实到核验通过的
   金额才计入已核到账，没有银行确认的金额一律保持「待核 / 待到账核验」。
2. 银行凭证（BK-*）是钱款归属的唯一凭据：凭证必须绑定到具体付款单（BR-*）与
   项目编号（FN-*），其他工程的凭证不能替 FN-902 认到账。
3. 工程结算按「到账凭证号」幂等：同一份到账凭证无论确认请求重复多少次、回包
   是否丢失，只产生一条工程结算、只参与一次结算计数；丢失回包可用工程实到恢复
   凭据（RC-* / JS-*）回查原结算。
4. 三类情形严格区分：可用款（银行已核到账且未被已核冲正）、已核冲销（银行已
   核验的冲正，净额归零或部分冲减，可辨认）、待补材料（凭证已登记但银行金额
   未确认 / 回包超时）。待核金额绝不能被当成零到账。
5. 银行回包超时与「本次确认 / 旧冲正处理」的冲突单独识别，不静默合并、不重复
   计数。

数据存放在 store 的 ``fund_receipt`` 集合（每个付款单一个案件，凭证与结算内嵌），
并把台账投影同步到 ``fund_allocate``；跨集合写入在同一个 sqlite 事务内完成。
"""
from __future__ import annotations

import secrets
from datetime import datetime
from typing import Any

from app.store import store

COLLECTION = "fund_receipt"
FUND_MODULE = "fund_allocate"
ENGINEERING_MODULE = "engineering_treat"

BUCKET_AVAILABLE = "available"
BUCKET_REVERSED = "verified_reversal"
BUCKET_PENDING = "pending_material"

BUCKET_LABELS = {
    BUCKET_AVAILABLE: "可用款",
    BUCKET_REVERSED: "已核冲销",
    BUCKET_PENDING: "待补材料",
}

VERIFY_PENDING = "待核"
VERIFY_OK = "已核"
VERIFY_TIMEOUT = "核对超时"
VERIFY_CONFLICT = "核对冲突"
UNVERIFIED_STATUSES = {VERIFY_PENDING, VERIFY_TIMEOUT, VERIFY_CONFLICT}


def now_text() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def parse_money(value: Any) -> float | None:
    """把 150000、'150000'、'15万'、'1,500.00 元' 统一解析为元；无法解析返回 None。"""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    for ch in ("，", ",", "¥", "￥", "元", " ", "　"):
        text = text.replace(ch, "")
    multiplier = 1.0
    if text.endswith("万"):
        multiplier = 10000.0
        text = text[:-1]
    elif text.endswith("w") or text.endswith("W"):
        multiplier = 10000.0
        text = text[:-1]
    try:
        return float(text) * multiplier
    except ValueError:
        return None


def yuan_to_wan(value: float | None) -> float:
    if value is None:
        return 0.0
    return round(value / 10000.0, 4)


def pick(values: dict[str, Any], *keys: str, default: Any = None) -> Any:
    """按候选键名取参，兼容中文业务字段与 snake_case 别名。"""
    for key in keys:
        if key in values and values[key] is not None and values[key] != "":
            return values[key]
    return default


def as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on", "是", "模拟"}


def normalize_engineering_ref(ref: Any) -> str:
    """把 4 / '4' / 'engineering_treat-4' 统一成 'engineering_treat-4'。"""
    if ref is None:
        return ""
    text = str(ref).strip()
    if text.startswith("engineering_treat-"):
        return text
    if text.isdigit():
        return f"engineering_treat-{text}"
    return text


def add_event(case: dict[str, Any], kind: str, actor: str, detail: str, *,
              target: str = "", level: str = "info", at: str | None = None) -> None:
    case.setdefault("events", []).append({
        "时间": at or now_text(),
        "类型": kind,
        "对象": target,
        "操作席/人": actor,
        "说明": detail,
        "级别": level,
    })


# ─────────────────────────────────────────────────────────────────────────────
# 纯分类逻辑
# ─────────────────────────────────────────────────────────────────────────────

def classify_case(case: dict[str, Any]) -> dict[str, Any]:
    """计算一个付款案件的到账/冲正金额与状态分类。"""
    vouchers = case.get("vouchers", []) or []
    credits = [v for v in vouchers if v.get("凭证类型") == "到账回执"]
    reversals = [v for v in vouchers if v.get("凭证类型") == "冲正凭证"]

    verified_credits = [
        v for v in credits
        if v.get("核验状态") == VERIFY_OK and parse_money(v.get("核验金额")) is not None
    ]
    verified_reversals = [
        v for v in reversals if v.get("核验状态") == VERIFY_OK
    ]
    pending_vouchers = [v for v in vouchers if v.get("核验状态") in UNVERIFIED_STATUSES]

    confirmed_in = sum(parse_money(v.get("核验金额")) or 0.0 for v in verified_credits)
    reversed_out = sum(
        parse_money(v.get("核验金额"))
        if parse_money(v.get("核验金额")) is not None
        else parse_money(v.get("金额")) or 0.0
        for v in verified_reversals
    )
    net_available = max(0.0, confirmed_in - reversed_out)
    fully_reversed = confirmed_in > 0 and reversed_out >= confirmed_in - 1e-9
    partial_reversed = 0 < reversed_out < confirmed_in - 1e-9
    pending_reversal = any(
        v.get("凭证类型") == "冲正凭证" and v.get("核验状态") in UNVERIFIED_STATUSES
        for v in reversals
    )
    zero_amount_verified_reversal = any(
        v.get("核验状态") == VERIFY_OK and (parse_money(v.get("核验金额")) or 0.0) == 0
        for v in verified_reversals
    )
    has_unverified_credit = any(
        v.get("凭证类型") == "到账回执" and v.get("核验状态") in UNVERIFIED_STATUSES
        for v in credits
    )

    if fully_reversed:
        status_label = "已核冲销"
    elif partial_reversed:
        status_label = "部分冲销"
    elif pending_reversal:
        status_label = "冲正待核"
    elif verified_credits:
        status_label = "已核到账"
    else:
        status_label = "待核"

    if not verified_credits and pending_vouchers:
        bucket = BUCKET_PENDING
    elif fully_reversed:
        bucket = BUCKET_REVERSED
    else:
        bucket = BUCKET_AVAILABLE

    return {
        "案件状态": status_label,
        "主分类": bucket,
        "已核到账金额": round(confirmed_in, 2),
        "已核冲销金额": round(reversed_out, 2),
        "当前可用净额": round(net_available, 2),
        "待核凭证数": len(pending_vouchers),
        "冲正待核": pending_reversal,
        "有未核到账凭证": has_unverified_credit,
        "已核零元冲销": zero_amount_verified_reversal,
        "全额冲销": fully_reversed,
        "部分冲销": partial_reversed,
        "待核凭证": [v.get("凭证号") for v in pending_vouchers],
    }


def _voucher_item(case: dict[str, Any], voucher: dict[str, Any], cls: dict[str, Any]) -> dict[str, Any]:
    """把一张凭证渲染成工程恢复凭据视图里的一个分桶条目。"""
    settlement = case.get("settlement") or None
    is_credit = voucher.get("凭证类型") == "到账回执"
    verified = voucher.get("核验状态") == VERIFY_OK
    amount = parse_money(voucher.get("核验金额"))
    if amount is None:
        amount = parse_money(voucher.get("金额"))

    if is_credit:
        if not verified:
            bucket = BUCKET_PENDING
            reason = "到账凭证尚未取得银行确认金额（待核/超时），保持待补材料，不能按零到账计入工程结算"
        elif cls["全额冲销"]:
            bucket = BUCKET_REVERSED
            reason = "到账回执已被银行核验的冲正凭证全额抵消，净额为零：可辨认的已核冲销，不是待核零到账"
        elif cls["部分冲销"]:
            bucket = BUCKET_REVERSED
            reason = f"到账回执已有 {cls['已核冲销金额']:.0f} 元经银行核验冲正，剩余 {cls['当前可用净额']:.0f} 元仍为可用款"
        else:
            bucket = BUCKET_AVAILABLE
            if cls["冲正待核"]:
                reason = "银行已核到账，恢复凭据有效，可计入工程实际结算；存在尚未核验金额的冲正凭证，不冲减本次已核款"
            else:
                reason = "银行凭证已核实到，工程实到恢复凭据有效，计入实际工程结算"
    else:
        if verified:
            bucket = BUCKET_REVERSED
            if (parse_money(voucher.get("核验金额")) or 0.0) == 0:
                reason = "冲正凭证已经银行核验，冲销金额为 0 元（已核零元冲销），作为独立冲销事件辨认，不产生到账"
            else:
                reason = "冲正凭证已经银行核验，按冲正金额抵消原到账；冲正只扣减、不新增结算，不能与原回执重复计数"
        else:
            bucket = BUCKET_PENDING
            reason = "冲正凭证已补登记但尚无可核银行金额/回包未确认，保持待补材料；在银行核验前不得把它当作已生效零冲销"

    return {
        "bucket": bucket,
        "bucket_label": BUCKET_LABELS[bucket],
        "项目编号": case.get("项目编号"),
        "项目名称": case.get("项目名称"),
        "付款单号": case.get("付款单号"),
        "期次": case.get("期次"),
        "关联工程": case.get("关联工程"),
        "隐患点编号": case.get("隐患点编号"),
        "凭证号": voucher.get("凭证号"),
        "凭证类型": voucher.get("凭证类型"),
        "票面金额": parse_money(voucher.get("金额")),
        "核验金额": parse_money(voucher.get("核验金额")),
        "金额是否已核": verified and parse_money(voucher.get("核验金额")) is not None,
        "核验状态": voucher.get("核验状态"),
        "冲正原凭证": voucher.get("冲正原凭证"),
        "银行回包号": voucher.get("银行回包号"),
        "核对时间": voucher.get("核对时间"),
        "结算凭据号": (settlement or {}).get("结算凭据号") if is_credit else (settlement or {}).get("结算凭据号"),
        "恢复凭据号": (settlement or {}).get("恢复凭据号") if is_credit else None,
        "结算金额": (settlement or {}).get("结算金额") if is_credit else None,
        "结算状态": (settlement or {}).get("状态") if is_credit else None,
        "结算确认时间": (settlement or {}).get("确认时间") if is_credit else None,
        "回包状态": (settlement or {}).get("回包状态") if is_credit else None,
        "关联原结算凭据号": (settlement or {}).get("结算凭据号") if not is_credit and settlement else None,
        "case_状态": case.get("案件状态"),
        "classification": cls,
        "reason": reason,
    }


def build_buckets(cases: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    buckets = {BUCKET_AVAILABLE: [], BUCKET_REVERSED: [], BUCKET_PENDING: []}
    for case in cases:
        cls = classify_case(case)
        for voucher in case.get("vouchers", []) or []:
            item = _voucher_item(case, voucher, cls)
            buckets[item["bucket"]].append(item)
    return buckets


def settlement_records(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for case in cases:
        s = case.get("settlement")
        if s:
            row = dict(s)
            row["_付款单号"] = case.get("付款单号")
            row["_项目编号"] = case.get("项目编号")
            row["_关联工程"] = case.get("关联工程")
            out.append(row)
    return out


def double_count_check(cases: list[dict[str, Any]]) -> dict[str, Any]:
    settlements = settlement_records(cases)
    by_voucher: dict[str, int] = {}
    for s in settlements:
        vno = s.get("银行凭证号")
        by_voucher[vno] = by_voucher.get(vno, 0) + 1
    duplicates = {vno: count for vno, count in by_voucher.items() if count > 1}
    return {
        "结算记录数": len(settlements),
        "去重到账凭证数": len(by_voucher),
        "重复计数凭证": duplicates,
        "存在重复计数": bool(duplicates),
        "计数规则": "一份到账凭证最多一条工程结算；重复确认幂等返回原凭据；冲正凭证只冲减不结算",
    }


# ─────────────────────────────────────────────────────────────────────────────
# 领域服务
# ─────────────────────────────────────────────────────────────────────────────

class ReceiptDomainService:
    MODULE = COLLECTION

    # ---------- 只读聚合 ----------

    def _cases(self) -> list[dict[str, Any]]:
        return store.rows(COLLECTION)

    def find_case(self, payment_no: str) -> dict[str, Any] | None:
        return next(
            (c for c in self._cases() if str(c.get("付款单号")) == str(payment_no)),
            None,
        )

    def find_voucher(self, voucher_no: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        for case in self._cases():
            for voucher in case.get("vouchers", []) or []:
                if str(voucher.get("凭证号")) == str(voucher_no):
                    return case, voucher
        return None

    def find_settlement(
        self, *, recovery_no: str = "", credential_no: str = "",
        voucher_no: str = "", request_id: str = "",
    ) -> tuple[dict[str, Any], dict[str, Any]] | None:
        for case in self._cases():
            s = case.get("settlement")
            if not s:
                continue
            if recovery_no and s.get("恢复凭据号") == recovery_no:
                return case, s
            if credential_no and s.get("结算凭据号") == credential_no:
                return case, s
            if voucher_no and s.get("银行凭证号") == voucher_no:
                return case, s
            if request_id and s.get("确认请求号") == request_id:
                return case, s
        return None

    def trace(self, case: dict[str, Any]) -> dict[str, Any]:
        engineering_ref = case.get("关联工程", "")
        eng = next(
            (r for r in store.rows(ENGINEERING_MODULE)
             if f"engineering_treat-{r.get('id')}" == engineering_ref
             or str(r.get("id")) == str(engineering_ref).removeprefix("engineering_treat-")),
            None,
        )
        hazard = next(
            (r for r in store.rows("hazard_point")
             if r.get("隐患点编号") == case.get("隐患点编号")),
            None,
        )
        fund = None
        fid = case.get("fund_allocate_id")
        if fid is not None:
            fund = next((r for r in store.rows(FUND_MODULE) if r.get("id") == fid), None)
        if fund is None:
            fund = next(
                (r for r in store.rows(FUND_MODULE) if r.get("付款单号") == case.get("付款单号")),
                None,
            )
        return {
            "工程治理": eng,
            "隐患点": hazard,
            "资金台账原清单行": fund,
            "归属链路": [
                f"隐患点 {case.get('隐患点编号') or '—'}",
                f"治理工程 {engineering_ref or '—'}",
                f"资金台账 {('fund_allocate-' + str(fund['id'])) if fund else '未关联'}",
                f"付款登记 {case.get('付款单号')}",
                f"银行凭证 {'/'.join(v.get('凭证号', '') for v in case.get('vouchers', []))}",
            ],
        }

    def case_detail(self, payment_no: str) -> dict[str, Any] | None:
        case = self.find_case(payment_no)
        if case is None:
            return None
        cls = classify_case(case)
        return {
            "ok": True,
            "code": "CASE_FOUND",
            "message": f"已取回到账案件 {payment_no}",
            "case": case,
            "classification": cls,
            "buckets": build_buckets([case]),
            "trace": self.trace(case),
            "double_count": double_count_check([case]),
        }

    def detail_by_voucher(self, voucher_no: str) -> dict[str, Any] | None:
        found = self.find_voucher(voucher_no)
        if found is None:
            return None
        case, voucher = found
        detail = self.case_detail(case["付款单号"])
        detail["focus_voucher"] = voucher
        return detail

    def overview(self, project: str = "", engineering: str = "") -> dict[str, Any]:
        cases = self._cases()
        if project:
            cases = [c for c in cases if c.get("项目编号") == project]
        if engineering:
            ref = normalize_engineering_ref(engineering)
            cases = [c for c in cases if c.get("关联工程") == ref]
        buckets = build_buckets(cases)
        projects: dict[str, dict[str, Any]] = {}
        for case in cases:
            p = projects.setdefault(case.get("项目编号", "未编号"), {
                "项目编号": case.get("项目编号"),
                "项目名称": case.get("项目名称"),
                "关联工程": case.get("关联工程"),
                "期次": case.get("期次"),
                "付款单数": 0,
                "付款金额合计": 0.0,
                "案件状态": [],
                "付款单": [],
            })
            cls = classify_case(case)
            p["付款单数"] += 1
            p["付款金额合计"] = round(p["付款金额合计"] + (parse_money(case.get("付款金额")) or 0), 2)
            p["案件状态"].append({"付款单号": case.get("付款单号"), "状态": cls["案件状态"],
                                  "分类": cls["主分类"], "可用净额": cls["当前可用净额"]})
            p["付款单"].append({
                "付款单号": case.get("付款单号"),
                "期次": case.get("期次"),
                "期次序号": case.get("期次序号"),
                "付款金额": case.get("付款金额"),
                "案件状态": cls["案件状态"],
                "主分类": cls["主分类"],
                "classification": cls,
                "主到账凭证号": case.get("主到账凭证号"),
                "恢复凭据号": case.get("恢复凭据号"),
            })
        summary = {
            "案件数": len(cases),
            "项目数": len(projects),
            "可用款金额": round(sum(i["核验金额"] or 0 for i in buckets[BUCKET_AVAILABLE]
                                   if i["凭证类型"] == "到账回执"), 2),
            "已核冲销金额": round(sum(i["核验金额"] or 0 for i in buckets[BUCKET_REVERSED]
                                     if i["凭证类型"] == "冲正凭证"), 2),
            "待补材料凭证数": len(buckets[BUCKET_PENDING]),
            "结算去重检查": double_count_check(cases),
        }
        return {"ok": True, "code": "OVERVIEW", "message": "到账核验与工程实到恢复总览",
                "projects": list(projects.values()), "buckets": buckets, "summary": summary}

    def engineering_receipts(self, treat_ref: str) -> dict[str, Any]:
        ref = normalize_engineering_ref(treat_ref)
        eng = next(
            (r for r in store.rows(ENGINEERING_MODULE)
             if f"engineering_treat-{r.get('id')}" == ref),
            None,
        )
        cases = [c for c in self._cases() if c.get("关联工程") == ref]
        buckets = build_buckets(cases)
        settlements = settlement_records(cases)
        settled_amount = round(sum(s.get("结算金额") or 0 for s in settlements), 2)
        reversal_amount = round(sum(
            classify_case(c)["已核冲销金额"] for c in cases), 2)
        available = round(sum(classify_case(c)["当前可用净额"] for c in cases), 2)
        result = self.overview(engineering=ref)
        return {
            "ok": True,
            "code": "ENGINEERING_RECEIPTS",
            "message": f"工程 {ref} 的实到恢复凭据视图",
            "engineering": eng or {"关联工程": ref, "状态": "未在工程治理台账找到"},
            "cases": cases,
            "buckets": buckets,
            "summary": {
                "付款单数": len(cases),
                "结算凭据数": len(settlements),
                "去重到账凭证数": len({s.get("银行凭证号") for s in settlements}),
                "历史已结算金额": settled_amount,
                "已核冲销金额": reversal_amount,
                "当前可用净额": available,
                "待补材料凭证数": len(buckets[BUCKET_PENDING]),
                "重复计数检查": double_count_check(cases),
            },
            "overview": result,
        }

    # ---------- 台账投影（在同一事务文档内同步 fund_allocate） ----------

    def _sync_fund_row(self, fund_rows: list[dict[str, Any]], case: dict[str, Any]) -> None:
        fid = case.get("fund_allocate_id")
        row = next((r for r in fund_rows if fid is not None and r.get("id") == fid), None)
        if row is None:
            row = next((r for r in fund_rows if r.get("付款单号") == case.get("付款单号")), None)
        cls = classify_case(case)
        if row is None:
            new_id = max((int(r.get("id", 0)) for r in fund_rows), default=0) + 1
            row = {
                "id": new_id, "status": "已拨付", "pending": False, "abnormal": False,
                "项目名称": case.get("项目名称", ""),
                "关联工程": case.get("关联工程", ""),
                "资金来源": case.get("资金来源", "地质灾害防治专项资金"),
                "申请金额": yuan_to_wan(parse_money(case.get("付款金额"))),
                "批准金额": yuan_to_wan(parse_money(case.get("付款金额"))),
                "到账金额": yuan_to_wan(cls["当前可用净额"]),
                "经办人": case.get("经办人") or case.get("登记人", ""),
                "登记日期": case.get("登记日期", ""),
                "备注说明": case.get("备注说明", ""),
            }
            fund_rows.append(row)
            case["fund_allocate_id"] = new_id
        # 关联字段始终对齐，保证工作台与详情页能回到同一银行凭证
        row["项目编号"] = case.get("项目编号")
        row["期次"] = case.get("期次")
        row["付款单号"] = case.get("付款单号")
        row["银行凭证号"] = case.get("主到账凭证号")
        row["冲正凭证号"] = case.get("最新冲正凭证号")
        row["恢复凭据号"] = case.get("恢复凭据号")
        row["到账核验状态"] = cls["案件状态"]
        if cls["全额冲销"]:
            row["status"] = "已拨付"
            row["pending"] = False
            row["abnormal"] = True
            row["到账金额"] = 0.0
            row["冲正金额(万元)"] = yuan_to_wan(cls["已核冲销金额"])
        elif cls["案件状态"] in ("已核到账", "冲正待核", "部分冲销"):
            row["status"] = "已拨付"
            row["pending"] = False
            row["abnormal"] = cls["部分冲销"]
            row["到账金额"] = yuan_to_wan(cls["已核到账金额"])
            if cls["已核冲销金额"]:
                row["冲正金额(万元)"] = yuan_to_wan(cls["已核冲销金额"])
        else:
            # 没有银行确认：绝不能写成已拨付
            if row.get("status") not in ("已使用",):
                row["status"] = "待到账核验"
            row["pending"] = True
            row["abnormal"] = False
            row["到账金额"] = row.get("到账金额") or 0
            row["核验提示"] = "尚无银行实到核验，待银行核对后才可登记为已拨付"

    # ---------- 写操作 ----------

    def reset_scenario(self, mode: str = "seed") -> dict[str, Any]:
        """恢复演练数据。

        mode='seed'：内置事件链（BK-208 已核、结算回包已丢失、BK-216 待核），
        同时把 fund_allocate 台账投影恢复为 seed.py 中的初始行。
        mode='drill'：把 BR-431 回退到「真实银行核对 BK-208 已收到、工程尚未确认、
        BK-216 尚未补报」的起点，供按任务书顺序完整演练
        工程确认 → 模拟回包丢失 → 补登记冲正 → 银行核验冲正 → 恢复原确认。
        """
        from copy import deepcopy

        from app.scenario import fresh_cases
        from app.seed import SEED_ROWS

        cases = fresh_cases()
        fund_rows = deepcopy(SEED_ROWS[FUND_MODULE])
        if mode == "drill":
            c431 = next((c for c in cases if c.get("付款单号") == "BR-431"), None)
            if c431 is not None:
                c431["vouchers"] = [v for v in c431.get("vouchers", []) if v.get("凭证号") == "BK-208"]
                c431["最新冲正凭证号"] = None
                c431["settlement"] = None
                c431["结算凭据号"] = None
                c431["恢复凭据号"] = None
                c431["核验状态"] = "已核"
                c431["案件状态"] = "已核到账"
                # 只保留到 BK-208 核对通过为止的事件（去掉工程确认/丢包/BK-216）
                c431["events"] = [e for e in c431.get("events", []) if str(e.get("时间", "")) <= "2026-12-03T10:12:00"]
            f4 = next((r for r in fund_rows if r.get("id") == 4), None)
            if f4 is not None:
                f4.update({
                    "status": "已拨付", "pending": False, "abnormal": False,
                    "到账金额": 15.0, "到账核验状态": "已核到账",
                    "冲正凭证号": None, "恢复凭据号": None, "核验提示": None,
                })
        with store.edit_modules([COLLECTION, FUND_MODULE]) as docs:
            docs[COLLECTION][:] = cases
            docs[FUND_MODULE][:] = fund_rows
        return self.overview()

    def register_payment(self, values: dict[str, Any]) -> dict[str, Any]:
        payment_no = str(pick(values, "付款单号", "payment_no", "BR", default="") or "").strip()
        project = str(pick(values, "项目编号", "project_code", "FN", default="") or "").strip()
        engineering = normalize_engineering_ref(pick(values, "关联工程", "engineering", "工程"))
        if not payment_no:
            with store.edit(COLLECTION) as records:
                max_no = 430
                for c in records:
                    digits = "".join(ch for ch in str(c.get("付款单号", "")) if ch.isdigit())
                    if digits:
                        max_no = max(max_no, int(digits))
                payment_no = f"BR-{max_no + 1}"
        if engineering:
            exists = any(
                f"engineering_treat-{r.get('id')}" == engineering
                for r in store.rows(ENGINEERING_MODULE)
            )
            if not exists:
                return {"ok": False, "code": "ENGINEERING_NOT_FOUND",
                        "message": f"关联工程 {engineering} 不在工程治理台账中，不能登记到账案件"}
        created: dict[str, Any] | None = None
        with store.edit_modules([COLLECTION, FUND_MODULE]) as docs:
            cases = docs[COLLECTION]
            existing = next((c for c in cases if str(c.get("付款单号")) == payment_no), None)
            if existing is not None:
                return {"ok": True, "code": "PAYMENT_EXISTS", "repeated": True, "duplicate": True,
                        "message": f"付款单 {payment_no} 已登记，重复提交未新建案件",
                        "case": existing, "classification": classify_case(existing)}
            case = {
                "id": max((int(c.get("id", 0)) for c in cases), default=0) + 1,
                "付款单号": payment_no,
                "项目编号": project,
                "项目名称": str(pick(values, "项目名称", "project_name", default="") or project or payment_no),
                "关联工程": engineering,
                "工程名称": pick(values, "工程名称", default=""),
                "隐患点编号": pick(values, "隐患点编号", default=""),
                "期次": str(pick(values, "期次", "period", default="") or ""),
                "期次序号": pick(values, "期次序号", default=1),
                "付款金额": parse_money(pick(values, "付款金额", "amount", default=None)),
                "登记实到金额": parse_money(pick(values, "实到金额", "登记实到金额", default=None)),
                "经办人": pick(values, "经办人", default=""),
                "登记席位": pick(values, "登记席位", "seat", default="资金登记工作台"),
                "登记人": pick(values, "登记人", "operator", default=""),
                "登记日期": str(pick(values, "登记日期", default=datetime.now().date().isoformat())),
                "fund_allocate_id": pick(values, "fund_allocate_id", default=None),
                "核验状态": "待核",
                "案件状态": "待核",
                "主到账凭证号": None,
                "最新冲正凭证号": None,
                "结算凭据号": None,
                "恢复凭据号": None,
                "备注说明": pick(values, "备注说明", "remark", default=""),
                "vouchers": [],
                "settlement": None,
                "events": [],
            }
            add_event(case, "到账登记", f"{case['登记人'] or case['经办人']}（{case['登记席位']}）",
                      f"登记付款单 {payment_no}：项目 {project or '—'}，期次 {case['期次'] or '—'}，"
                      f"付款金额 {case['付款金额']} 元；尚未取得银行实到核验", target=payment_no)
            cases.append(case)
            self._sync_fund_row(docs[FUND_MODULE], case)
            created = case
        return {"ok": True, "code": "PAYMENT_REGISTERED",
                "message": f"付款单 {payment_no} 已登记；无银行确认金额前保持待核，不会标记已拨付",
                "case": created, "classification": classify_case(created),
                "detail": self.case_detail(payment_no)}

    def register_voucher(self, values: dict[str, Any]) -> dict[str, Any]:
        voucher_no = str(pick(values, "凭证号", "voucher_no", "BK", default="") or "").strip()
        payment_no = str(pick(values, "付款单号", "payment_no", "BR", default="") or "").strip()
        if not voucher_no:
            return {"ok": False, "code": "VOUCHER_NO_REQUIRED", "message": "缺少银行凭证号（如 BK-208）"}
        if not payment_no:
            return {"ok": False, "code": "PAYMENT_NO_REQUIRED", "message": "登记银行凭证必须指定归属付款单（如 BR-431）"}
        with store.edit_modules([COLLECTION, FUND_MODULE]) as docs:
            cases = docs[COLLECTION]
            case = next((c for c in cases if str(c.get("付款单号")) == payment_no), None)
            if case is None:
                return {"ok": False, "code": "PAYMENT_NOT_FOUND",
                        "message": f"付款单 {payment_no} 不存在，凭证 {voucher_no} 无法归属"}
            owner = next(
                (c for c in cases for v in c.get("vouchers", []) if str(v.get("凭证号")) == voucher_no),
                None,
            )
            if owner is not None and owner is not case:
                return {"ok": False, "code": "VOUCHER_OWNERSHIP_CONFLICT",
                        "message": f"银行凭证 {voucher_no} 已归属付款单 {owner.get('付款单号')}（项目 {owner.get('项目编号')}），"
                                   f"不能再登记到 {payment_no}",
                        "existing_owner": {"付款单号": owner.get("付款单号"), "项目编号": owner.get("项目编号")}}
            existing = next((v for v in case.get("vouchers", []) if str(v.get("凭证号")) == voucher_no), None)
            if existing is not None:
                return {"ok": True, "code": "VOUCHER_EXISTS", "repeated": True, "duplicate": True,
                        "message": f"银行凭证 {voucher_no} 已登记（重复补报幂等返回原凭证，不新建）",
                        "voucher": existing, "case": case, "classification": classify_case(case)}

            vtype = str(pick(values, "凭证类型", "voucher_type", "type", default="到账回执") or "到账回执")
            if vtype not in ("到账回执", "冲正凭证"):
                return {"ok": False, "code": "BAD_VOUCHER_TYPE",
                        "message": f"凭证类型只能是「到账回执」或「冲正凭证」，收到 {vtype}"}
            project = str(pick(values, "项目编号", "project_code", default="") or "")
            if project and project != case.get("项目编号"):
                return {"ok": False, "code": "VOUCHER_OWNERSHIP_MISMATCH",
                        "message": f"凭证申报项目 {project} 与付款单归属项目 {case.get('项目编号')} 不一致，"
                                   f"其他工程的银行凭证不能替 {case.get('项目编号')} 认到账"}
            reversal_original = pick(values, "冲正原凭证", "original_voucher", default=None)
            if vtype == "冲正凭证":
                if not reversal_original:
                    credits = [v.get("凭证号") for v in case.get("vouchers", []) if v.get("凭证类型") == "到账回执"]
                    reversal_original = case.get("主到账凭证号") or (credits[0] if credits else None)
                if reversal_original and not any(
                    v.get("凭证号") == reversal_original for v in case.get("vouchers", [])
                ):
                    return {"ok": False, "code": "REVERSAL_TARGET_NOT_FOUND",
                            "message": f"冲正凭证 {voucher_no} 指向的原到账凭证 {reversal_original} "
                                       f"不属于付款单 {payment_no}，不能跨单冲正"}
            amount = parse_money(pick(values, "金额", "amount", "票面金额", default=None))
            voucher = {
                "凭证号": voucher_no,
                "凭证类型": vtype,
                "付款单号": payment_no,
                "项目编号": case.get("项目编号"),
                "关联工程": case.get("关联工程"),
                "金额": amount,
                "核验金额": None,
                "核验状态": VERIFY_PENDING,
                "银行回包号": "",
                "核对请求号": pick(values, "request_id", "核对请求号", default=""),
                "核对时间": None,
                "核对次数": 0,
                "重复核对次数": 0,
                "冲正原凭证": reversal_original,
                "登记席位": pick(values, "登记席位", "seat", default="资金登记工作台"),
                "登记时间": now_text(),
                "备注": pick(values, "备注", "remark", default=""),
            }
            case.setdefault("vouchers", []).append(voucher)
            if vtype == "到账回执":
                case["主到账凭证号"] = voucher_no
            else:
                case["最新冲正凭证号"] = voucher_no
                add_event(case, "冲正补登记", voucher["登记席位"],
                          f"补登记银行冲正凭证 {voucher_no}（指向原回执 {reversal_original}）；"
                          + ("票面金额 " + str(amount) + " 元，" if amount is not None else "尚无可核金额，")
                          + "核验前保持待核，不得按零到账处理",
                          target=voucher_no, level="warn")
            if vtype == "到账回执":
                add_event(case, "凭证登记", voucher["登记席位"],
                          f"登记银行到账回执 {voucher_no}，票面金额 {amount} 元，提交银行实到核验",
                          target=voucher_no)
            case["案件状态"] = classify_case(case)["案件状态"]
            self._sync_fund_row(docs[FUND_MODULE], case)
        return {"ok": True, "code": "VOUCHER_REGISTERED",
                "message": f"银行凭证 {voucher_no}（{vtype}）已登记，等待银行实到核验",
                "voucher": voucher, "case": case, "classification": classify_case(case)}

    def _verify_core(self, cases: list[dict[str, Any]], voucher_no: str,
                     values: dict[str, Any]) -> dict[str, Any]:
        """在给定案件文档上执行银行核对核心逻辑（调用方负责事务）。"""
        found = next(
            ((c, v) for c in cases for v in c.get("vouchers", []) if str(v.get("凭证号")) == str(voucher_no)),
            None,
        )
        if found is None:
            return {"ok": False, "code": "VOUCHER_NOT_FOUND", "message": f"银行凭证 {voucher_no} 不存在"}
        case, voucher = found
        actor = str(pick(values, "actor", "操作席", default="银行核对接口"))

        if as_bool(pick(values, "simulate_timeout", "模拟超时", "timeout", default=False)):
            voucher["核验状态"] = VERIFY_TIMEOUT
            voucher["核对次数"] = int(voucher.get("核对次数") or 0) + 1
            req = pick(values, "request_id", "核对请求号", default=f"BREQ-TIMEOUT-{voucher_no}-{datetime.now().strftime('%H%M%S')}")
            voucher["核对请求号"] = req
            add_event(case, "银行回包超时", actor,
                      f"凭证 {voucher_no} 的第 {voucher['核对次数']} 次核对请求 {req} 未收到银行回包，"
                      f"标记「核对超时」，本次确认与后续旧冲正处理的冲突可在详情页分别识别",
                      target=voucher_no, level="error")
            case["案件状态"] = classify_case(case)["案件状态"]
            return {"ok": False, "code": "BANK_TIMEOUT",
                    "message": f"银行核对回包超时：{voucher_no} 仍未取得确认金额，保持待核/超时，可重试",
                    "voucher": voucher, "case": case, "classification": classify_case(case)}

        # 已核凭证的重复核对：幂等返回，不重复施加效果
        if voucher.get("核验状态") == VERIFY_OK and not as_bool(pick(values, "force", "强制重新核对", default=False)):
            voucher["重复核对次数"] = int(voucher.get("重复核对次数") or 0) + 1
            add_event(case, "重复核对", actor,
                      f"凭证 {voucher_no} 已核（{voucher.get('核验金额')} 元），重复核对请求幂等返回原核对结果",
                      target=voucher_no)
            return {"ok": True, "code": "ALREADY_VERIFIED", "repeated": True,
                    "message": f"凭证 {voucher_no} 早已银行核验通过，重复请求只返回原结果",
                    "voucher": voucher, "case": case, "classification": classify_case(case)}

        # 金额确认：显式传入（含 0）优先；否则用票面金额；都没有则不得凭空记零
        if "核验金额" in values and values.get("核验金额") != "":
            verified_amount = parse_money(values.get("核验金额"))
        elif "verified_amount" in values and values.get("verified_amount") != "":
            verified_amount = parse_money(values.get("verified_amount"))
        else:
            verified_amount = parse_money(voucher.get("金额"))
        if verified_amount is None:
            voucher["核验状态"] = VERIFY_PENDING
            add_event(case, "核对缺金额", actor,
                      f"凭证 {voucher_no} 银行回包未携带可核金额（BK-216 情形），保持待核，严禁按 0 元处理",
                      target=voucher_no, level="warn")
            return {"ok": False, "code": "NO_VERIFIABLE_AMOUNT",
                    "message": f"凭证 {voucher_no} 尚无可核金额，保持待核（待补材料），不能当作零到账",
                    "voucher": voucher, "case": case, "classification": classify_case(case)}

        # 冲突识别：本次确认的是到账回执，而同一付款单已有「旧冲正处理」核验完成
        prior_reversal = next(
            (v for v in case.get("vouchers", [])
             if v.get("凭证类型") == "冲正凭证" and v.get("核验状态") == VERIFY_OK),
            None,
        )
        if voucher.get("凭证类型") == "到账回执" and prior_reversal is not None:
            voucher["核验状态"] = VERIFY_CONFLICT
            add_event(case, "核对冲突", actor,
                      f"本次确认 {voucher_no}（{verified_amount:.0f} 元）与旧冲正处理 "
                      f"{prior_reversal.get('凭证号')}（{prior_reversal.get('核对时间')} 已核）冲突；"
                      f"系统分别保留两条记录，不把本次确认重复计入结算",
                      target=voucher_no, level="error")
            return {"ok": False, "code": "CONFIRM_VS_REVERSAL_CONFLICT",
                    "message": f"本次银行确认 {voucher_no} 与已处理的旧冲正 {prior_reversal.get('凭证号')} 冲突，"
                               f"请以冲正后的净额为准并走恢复/调整，不得重复计数",
                    "current_confirmation": {
                        "凭证号": voucher_no, "核验金额": verified_amount,
                        "核对请求号": values.get("request_id") or voucher.get("核对请求号"),
                        "时间": now_text(),
                    },
                    "prior_reversal": {
                        "凭证号": prior_reversal.get("凭证号"),
                        "核验金额": prior_reversal.get("核验金额"),
                        "核对时间": prior_reversal.get("核对时间"),
                        "银行回包号": prior_reversal.get("银行回包号"),
                    },
                    "voucher": voucher, "case": case, "classification": classify_case(case)}

        voucher["核验状态"] = VERIFY_OK
        voucher["核验金额"] = int(verified_amount) if float(verified_amount).is_integer() else round(verified_amount, 2)
        voucher["核对时间"] = str(pick(values, "核对时间", default=now_text()))
        voucher["核对次数"] = int(voucher.get("核对次数") or 0) + 1
        voucher["核对请求号"] = str(pick(values, "request_id", "核对请求号",
                                         default=f"BREQ-{voucher_no}-{datetime.now().strftime('%Y%m%d%H%M%S')}"))
        voucher["银行回包号"] = str(pick(values, "银行回包号", "bank_ack",
                                         default=f"BANK-ACK-{voucher_no}-{datetime.now().strftime('%Y%m%d-%H%M')}"))
        kind = "冲正核对" if voucher.get("凭证类型") == "冲正凭证" else "银行核对"
        add_event(case, kind, actor,
                  f"凭证 {voucher_no} 银行核对通过：确认金额 {voucher['核验金额']} 元，回包 {voucher['银行回包号']}",
                  target=voucher_no,
                  level="warn" if voucher.get("凭证类型") == "冲正凭证" else "info")

        cls = classify_case(case)
        case["案件状态"] = cls["案件状态"]
        # 冲正核验完成后，给既有结算打冲销标记（历史结算不删除、不新增）
        settlement = case.get("settlement")
        if settlement and voucher.get("凭证类型") == "冲正凭证":
            settlement["冲销状态"] = "已核冲销" if cls["全额冲销"] else "部分冲销"
            add_event(case, "结算冲销标记", "工程实到恢复凭据",
                      f"原结算 {settlement.get('结算凭据号')}（凭 {settlement.get('银行凭证号')} "
                      f"{settlement.get('结算金额')} 元）保留为当时已结算事实，按已核冲正 {voucher_no} 扣减，"
                      f"不新增结算、不重复计数",
                      target=settlement.get("结算凭据号"), level="warn")
        return {"ok": True, "code": "VERIFIED",
                "message": f"银行核对完成：{voucher_no} 已核 {voucher['核验金额']} 元（{cls['案件状态']}）",
                "voucher": voucher, "case": case, "classification": cls}

    def verify_voucher(self, voucher_no: str, values: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        with store.edit_modules([COLLECTION, FUND_MODULE]) as docs:
            cases = docs[COLLECTION]
            result = self._verify_core(cases, voucher_no, values)
            case = result.get("case")
            if case is not None:
                self._sync_fund_row(docs[FUND_MODULE], case)
        # 事务提交后再组装跨模块追溯（trace 需读取工程/隐患/台账集合）
        if result.get("case") is not None:
            result["buckets"] = build_buckets([result["case"]])
            result["trace"] = self.trace(result["case"])
        return result

    def _confirm_core(self, cases: list[dict[str, Any]], values: dict[str, Any]) -> dict[str, Any]:
        voucher_no = str(pick(values, "银行凭证号", "voucher_no", "凭证号", default="") or "").strip()
        if not voucher_no:
            return {"ok": False, "code": "VOUCHER_NO_REQUIRED",
                    "message": "工程确认结算必须指定已核银行到账凭证号（如 BK-208）"}
        found = next(
            ((c, v) for c in cases for v in c.get("vouchers", []) if str(v.get("凭证号")) == voucher_no),
            None,
        )
        if found is None:
            return {"ok": False, "code": "VOUCHER_NOT_FOUND",
                    "message": f"银行凭证 {voucher_no} 不存在，不能据此确认工程结算"}
        case, voucher = found

        project = str(pick(values, "项目编号", "project_code", default="") or "").strip()
        engineering = normalize_engineering_ref(pick(values, "关联工程", "engineering", "工程"))
        if project and project != case.get("项目编号"):
            return {"ok": False, "code": "VOUCHER_OWNERSHIP_MISMATCH",
                    "message": f"凭证 {voucher_no} 归属项目 {case.get('项目编号')}/付款单 {case.get('付款单号')}，"
                               f"不能替项目 {project} 认到账；请回原清单按钱款归属核对",
                    "ownership": {"凭证号": voucher_no, "归属项目": case.get("项目编号"),
                                  "归属付款单": case.get("付款单号"), "归属工程": case.get("关联工程")}}
        if engineering and engineering != case.get("关联工程"):
            return {"ok": False, "code": "ENGINEERING_OWNERSHIP_MISMATCH",
                    "message": f"凭证 {voucher_no} 归属工程 {case.get('关联工程')}，与申请确认的工程 {engineering} 不一致"}
        if voucher.get("项目编号") and project and voucher.get("项目编号") != project:
            return {"ok": False, "code": "VOUCHER_OWNERSHIP_MISMATCH",
                    "message": f"凭证 {voucher_no} 自身项目归属为 {voucher.get('项目编号')}，与请求项目 {project} 不一致"}

        if voucher.get("凭证类型") != "到账回执":
            return {"ok": False, "code": "NOT_A_CREDIT_VOUCHER",
                    "message": f"{voucher_no} 是冲正凭证，只能用于冲减，不能作为到账计入工程结算"}
        if voucher.get("核验状态") != VERIFY_OK or parse_money(voucher.get("核验金额")) is None:
            return {"ok": False, "code": "PENDING_BANK_VERIFICATION",
                    "message": f"凭证 {voucher_no} 尚未取得银行实到确认（状态 {voucher.get('核验状态')}），"
                               f"金额保持待核，不能计入实际工程结算；请先完成银行核对"}
        amount = parse_money(voucher.get("核验金额")) or 0.0
        if amount <= 0:
            return {"ok": False, "code": "ZERO_AMOUNT_NOT_SETTABLE",
                    "message": f"凭证 {voucher_no} 已核金额为 0 元，无可计入工程结算的实到款（零元冲销请走冲销辨认）"}

        request_id = str(pick(values, "request_id", "确认请求号", default="") or "").strip()
        existing = case.get("settlement")
        if existing and existing.get("银行凭证号") == voucher_no:
            if request_id and existing.get("确认请求号") == request_id:
                return {"ok": True, "code": "SETTLEMENT_REPLAYED", "replayed": True, "same_request": True,
                        "message": f"同一确认请求 {request_id} 重复到达：返回原结算 {existing.get('结算凭据号')}，"
                                   f"不重复结算",
                        "settlement": existing, "case": case, "classification": classify_case(case)}
            existing["重复确认次数"] = int(existing.get("重复确认次数") or 0) + 1
            add_event(case, "重复确认拦截", "工程治理工作台",
                      f"到账凭证 {voucher_no} 的第 {existing['重复确认次数'] + 1} 次重复工程确认"
                      f"（请求 {request_id or '未带请求号'}）被幂等拦截：只参与一次工程结算",
                      target=existing.get("结算凭据号"), level="warn")
            return {"ok": True, "code": "SETTLEMENT_ALREADY_CONFIRMED", "replayed": True,
                    "duplicate_confirmation": True,
                    "message": f"到账凭证 {voucher_no} 已结算（{existing.get('结算凭据号')}）；"
                               f"重复确认只返回原恢复凭据，该笔钱不会重复计数",
                    "settlement": existing, "case": case, "classification": classify_case(case)}

        # 同一 request_id 可能因回包丢失而重放（即便案件上还没挂结算，也按请求号去重）
        if request_id:
            for other in cases:
                s = other.get("settlement")
                if s and s.get("确认请求号") == request_id:
                    return {"ok": True, "code": "SETTLEMENT_REPLAYED", "replayed": True, "same_request": True,
                            "message": f"确认请求 {request_id} 已处理，返回原结算 {s.get('结算凭据号')}",
                            "settlement": s, "case": other, "classification": classify_case(other)}

        cls = classify_case(case)
        if cls["全额冲销"]:
            return {"ok": False, "code": "REVERSED_CONFLICT",
                    "message": f"到账凭证 {voucher_no} 已被银行核验冲正（{case.get('最新冲正凭证号')}），"
                               f"不能再作为可用款首次计入工程结算；历史结算如需保留请走恢复/冲销标记",
                    "classification": cls}

        seq = len(settlement_records(cases)) + 1
        credential_no = f"JS-{case.get('项目编号')}-{voucher_no}-{seq:03d}"
        recovery_no = f"RC-{case.get('项目编号')}-{voucher_no}-{secrets.token_hex(3).upper()}"
        lost = as_bool(pick(values, "simulate_response_loss", "模拟回包丢失", "response_lost", default=False))
        settlement = {
            "结算凭据号": credential_no,
            "恢复凭据号": recovery_no,
            "项目编号": case.get("项目编号"),
            "付款单号": case.get("付款单号"),
            "银行凭证号": voucher_no,
            "关联工程": case.get("关联工程"),
            "隐患点编号": case.get("隐患点编号"),
            "结算金额": int(amount) if float(amount).is_integer() else round(amount, 2),
            "确认请求号": request_id or f"EREQ-{voucher_no}-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            "确认席位": "工程治理工作台",
            "确认人": pick(values, "operator", "确认人", default="徐工程"),
            "确认时间": now_text(),
            "状态": "已结算",
            "回包状态": "丢失" if lost else "正常",
            "恢复状态": "未恢复",
            "恢复次数": 0,
            "重复确认次数": 0,
            "冲销状态": "冲正待核" if cls["冲正待核"] else "无",
            "最后恢复时间": None,
        }
        case["settlement"] = settlement
        case["结算凭据号"] = credential_no
        case["恢复凭据号"] = recovery_no
        add_event(case, "工程确认结算", settlement["确认人"],
                  f"凭银行已核凭证 {voucher_no}（{settlement['结算金额']} 元）进入工程确认并计入实际工程结算；"
                  f"签发结算凭据 {credential_no} 与工程实到恢复凭据 {recovery_no}",
                  target=credential_no)
        if lost:
            add_event(case, "回包丢失", "浏览器",
                      "按演练设置模拟工程结算回包丢失：服务端已提交，客户端可凭恢复凭据回查",
                      target=credential_no, level="warn")
        case["案件状态"] = classify_case(case)["案件状态"]
        return {"ok": True, "code": "SETTLED",
                "message": f"工程确认完成：{voucher_no} 的 {settlement['结算金额']} 元已计入实际工程结算，"
                           f"恢复凭据 {recovery_no}",
                "settlement": settlement, "recovery_credential": settlement,
                "case": case, "classification": classify_case(case)}

    def confirm_settlement(self, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit_modules([COLLECTION, FUND_MODULE]) as docs:
            result = self._confirm_core(docs[COLLECTION], values)
            case = result.get("case")
            if case is not None and result.get("ok"):
                self._sync_fund_row(docs[FUND_MODULE], case)
                result["buckets"] = build_buckets([case])
                result["double_count"] = double_count_check(docs[COLLECTION])
        return result

    def recover_settlement(self, values: dict[str, Any]) -> dict[str, Any]:
        recovery_no = str(pick(values, "恢复凭据号", "recovery_no", "RC", default="") or "").strip()
        credential_no = str(pick(values, "结算凭据号", "credential_no", "JS", default="") or "").strip()
        voucher_no = str(pick(values, "银行凭证号", "voucher_no", default="") or "").strip()
        request_id = str(pick(values, "request_id", "确认请求号", default="") or "").strip()
        found = self.find_settlement(recovery_no=recovery_no, credential_no=credential_no,
                                     voucher_no=voucher_no, request_id=request_id)
        if found is None:
            return {"ok": False, "code": "NO_SETTLEMENT_FOUND",
                    "message": "未找到对应的工程结算或恢复凭据；请确认 RC/JS 凭据号或银行凭证号"}
        with store.edit(COLLECTION) as records:
            case = next(c for c in records if c.get("付款单号") == found[0].get("付款单号") or
                       c.get("settlement", {}).get("结算凭据号") == found[1].get("结算凭据号"))
            s = case["settlement"]
            s["恢复次数"] = int(s.get("恢复次数") or 0) + 1
            s["恢复状态"] = "已恢复"
            s["最后恢复时间"] = now_text()
            add_event(case, "恢复原确认", "工程治理工作台/到账详情页",
                      f"凭工程实到恢复凭据 {s.get('恢复凭据号')} 找回丢失回包对应的原结算 "
                      f"{s.get('结算凭据号')}：确认时间 {s.get('确认时间')}、金额 {s.get('结算金额')} 元，"
                      f"服务端当时已实际结算；本次恢复只读取/回传，不新增结算",
                      target=s.get("结算凭据号"))
            cls = classify_case(case)
        return {
            "ok": True,
            "code": "RECOVERED",
            "recovered": True,
            "message": f"已恢复原确认：{s.get('结算凭据号')} 早在 {s.get('确认时间')} 已实际结算 "
                       f"{s.get('结算金额')} 元，回包丢失不影响结算事实",
            "settlement": s,
            "case": case,
            "classification": cls,
            "buckets": build_buckets([case]),
            "historical_fact": {
                "当时是否已实际结算": True,
                "结算凭据号": s.get("结算凭据号"),
                "确认时间": s.get("确认时间"),
                "结算金额": s.get("结算金额"),
                "原回包状态": s.get("回包状态"),
                "恢复次数": s["恢复次数"],
            },
            "double_count": double_count_check([case]),
        }

    def list_settlements(self, project: str = "", engineering: str = "") -> dict[str, Any]:
        cases = self._cases()
        rows = settlement_records(cases)
        if project:
            rows = [s for s in rows if s.get("_项目编号") == project]
        if engineering:
            ref = normalize_engineering_ref(engineering)
            rows = [s for s in rows if s.get("_关联工程") == ref]
        return {"ok": True, "code": "SETTLEMENT_LIST", "items": rows,
                "total": len(rows), "double_count": double_count_check(
                    [c for c in cases if (not project or c.get("项目编号") == project)
                     and (not engineering or c.get("关联工程") == normalize_engineering_ref(engineering))])}

    # ---------- 通用资金动作的领域路由（供 /api/fund_allocate/{id}/actions 复用） ----------

    def fund_ledger_action(self, fund_id: int, action: str, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit_modules([FUND_MODULE, COLLECTION]) as docs:
            fund_rows = docs[FUND_MODULE]
            cases = docs[COLLECTION]
            row = next((r for r in fund_rows if r.get("id") == fund_id), None)
            if row is None:
                return {"ok": False, "code": "FUND_NOT_FOUND",
                        "message": f"资金台账 {fund_id} 不存在或已归档", "entry": None}
            case = next((c for c in cases if c.get("fund_allocate_id") == fund_id
                         or c.get("付款单号") == row.get("付款单号")), None)
            voucher_no = str(pick(values, "银行凭证号", "voucher_no", default=row.get("银行凭证号")) or "").strip()
            if not voucher_no and case is not None:
                voucher_no = case.get("主到账凭证号") or ""

            if action == "银行核对":
                if not voucher_no:
                    return {"ok": False, "code": "NO_VOUCHER_LINKED",
                            "message": "该台账行未关联银行凭证号，无法执行银行核对；请先在到账详情登记凭证",
                            "entry": row}
                result = self._verify_core(cases, voucher_no, values)
                if result.get("case") is not None:
                    self._sync_fund_row(fund_rows, result["case"])
                result["entry"] = next((r for r in fund_rows if r.get("id") == fund_id), row)
                return result

            if action == "到账登记":
                # 已有已核凭证：直接把台账投影对齐为已拨付
                verified_voucher = None
                if voucher_no and case is not None:
                    verified_voucher = next(
                        (v for v in case.get("vouchers", [])
                         if v.get("凭证号") == voucher_no and v.get("核验状态") == VERIFY_OK),
                        None,
                    )
                if verified_voucher is None and case is not None:
                    verified_voucher = next(
                        (v for v in case.get("vouchers", [])
                         if v.get("凭证类型") == "到账回执" and v.get("核验状态") == VERIFY_OK),
                        None,
                    )
                claimed = parse_money(pick(values, "实到金额", "到账金额", "amount", default=None))
                if claimed is None:
                    # 旧台账字段以万元计
                    legacy = row.get("到账金额")
                    if isinstance(legacy, (int, float)) and legacy:
                        claimed = float(legacy) * 10000.0
                if verified_voucher is not None:
                    if case is None:
                        # 凭证案件存在但未关联到本行：按凭证反查案件
                        found = next((c for c in cases for v in c.get("vouchers", [])
                                      if v.get("凭证号") == verified_voucher.get("凭证号")), None)
                        case = found
                    if case is not None:
                        self._sync_fund_row(fund_rows, case)
                    row["status"] = "已拨付"
                    row["pending"] = False
                    return {"ok": True, "code": "RECEIPT_CONFIRMED",
                            "message": f"到账登记完成：银行凭证 {verified_voucher.get('凭证号')} 已核实到 "
                                       f"{verified_voucher.get('核验金额')} 元，台账状态为已拨付，金额与状态一致",
                            "entry": row}
                # 关键修复：没有银行实到核验，绝不能把记录变成已拨付
                row["status"] = "待到账核验"
                row["pending"] = True
                row["到账核验状态"] = "待核"
                row["核验提示"] = ("到账登记已受理但缺少银行实到核验：无已核银行凭证/实到金额，"
                                  "记录保持「待到账核验」，银行核对通过后才转为已拨付")
                add_event_target = case
                if add_event_target is not None:
                    add_event(add_event_target, "到账登记", "资金登记工作台",
                              f"资金台账行 {fund_id} 执行到账登记：无银行已核金额，台账置为待到账核验",
                              target=row.get("付款单号") or str(fund_id), level="warn")
                return {"ok": True, "code": "RECEIPT_PENDING_VERIFICATION",
                        "message": "到账登记已受理，但没有银行实到核验金额：记录保持「待到账核验」，"
                                   "不会变为已拨付；请登记银行凭证并完成核对",
                        "entry": row, "pending_verification": True}

            return {"ok": False, "code": "ACTION_NOT_HANDLED",
                    "message": f"资金台账动作「{action}」不由到账核验领域处理", "entry": row}

    def engineering_action(self, treat_id: int, action: str, values: dict[str, Any]) -> dict[str, Any]:
        eng = next((r for r in store.rows(ENGINEERING_MODULE) if r.get("id") == treat_id), None)
        if eng is None:
            return {"ok": False, "code": "ENGINEERING_NOT_FOUND",
                    "message": f"治理工程 {treat_id} 不存在", "entry": None}
        ref = f"engineering_treat-{treat_id}"
        with store.edit(COLLECTION) as records:
            cases = [c for c in records if c.get("关联工程") == ref]
            if not cases:
                return {"ok": False, "code": "NO_RECEIPT_CASE",
                        "message": f"工程 {ref} 暂无到账核验案件；请先在资金拨付到账详情登记银行凭证",
                        "entry": eng}
            if action == "恢复实到凭据":
                voucher_no = str(pick(values, "银行凭证号", "voucher_no", default="") or "").strip()
                target_case = None
                if voucher_no:
                    target_case = next((c for c in cases
                                        if any(v.get("凭证号") == voucher_no for v in c.get("vouchers", []))), None)
                target_case = target_case or next((c for c in cases if c.get("settlement")), cases[0])
                s = target_case.get("settlement")
                if not s:
                    return {"ok": False, "code": "NO_SETTLEMENT_FOUND",
                            "message": f"工程 {ref} 尚无工程结算记录，无可恢复凭据", "entry": eng}
                values = {**values, "恢复凭据号": s.get("恢复凭据号")}
            elif action == "工程确认结算":
                voucher_no = str(pick(values, "银行凭证号", "voucher_no", default="") or "").strip()
                if not voucher_no:
                    # 默认取本工程下一筆已核未结算的到账回执；若都已结算则幂等返回首条原结算
                    candidate = None
                    for c in cases:
                        for v in c.get("vouchers", []):
                            if (v.get("凭证类型") == "到账回执" and v.get("核验状态") == VERIFY_OK
                                    and not c.get("settlement")):
                                candidate = v.get("凭证号")
                                break
                        if candidate:
                            break
                    if candidate:
                        values = {**values, "银行凭证号": candidate, "关联工程": ref}
                    else:
                        settled_case = next((c for c in cases if c.get("settlement")), None)
                        if settled_case:
                            values = {**values, "银行凭证号": settled_case["settlement"]["银行凭证号"],
                                      "关联工程": ref}
                        else:
                            return {"ok": False, "code": "NO_VERIFIED_VOUCHER",
                                    "message": f"工程 {ref} 没有已核银行到账凭证，不能进入工程确认", "entry": eng}
                else:
                    values = {**values, "关联工程": ref}
            else:
                return {"ok": False, "code": "ACTION_NOT_HANDLED",
                        "message": f"工程治理动作「{action}」不由到账核验领域处理", "entry": eng}

        # 事务外调用具体用例（它们各自开事务；这里仅做参数解析）
        if action == "恢复实到凭据":
            result = self.recover_settlement(values)
        else:
            result = self.confirm_settlement(values)
        result["entry"] = eng
        return result


receipt_domain = ReceiptDomainService()
