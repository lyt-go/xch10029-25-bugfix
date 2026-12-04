"""到账核验场景种子：FN-902 同一期两笔付款与 BR-431 / BK-208 / BK-216 事件链。

金额单位统一为「元」（资金台账旧字段仍沿用万元口径，投影同步时由领域服务换算）。
场景时间线（固定，便于回查与演练）：

- 2026-12-02 18:05  资金登记席登记 BR-431（FN-902 第11期第1笔）实到 150000，挂银行凭证 BK-208 待核
- 2026-12-03 10:12  银行真实核对回包：BK-208 已核，实到 150000
- 2026-12-03 10:20  同期货款第2笔 BR-432（180000）的 BK-209 已核
- 2026-12-03 11:05  工程治理凭 BK-208 进入工程确认并结算，签发恢复凭据 RC-...；浏览器丢失结算回包
- 2026-12-03 11:10  BR-432 工程确认正常回包
- 2026-12-03 16:40  另一席补报银行撤销 BR-431 这笔款的冲正凭证 BK-216，尚无可核金额（待补材料）

另有两个对照案件：
- BR-403 / FN-777：其他工程（喜德 HP-25005）的已核凭证 BK-301，不能替 FN-902 认到账
- BR-450 / FN-903：已核零元冲销样例（BK-220 到账 60000，BK-221 已核冲正 60000，净额为零）
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

# 新资金台账行（fund_allocate id 4/5/6）与新治理工程行（engineering_treat id 4/5）
# 在 seed.py 中引用这些常量，保证「原清单」与核验案件的外键一致。
# FN-777 对照案件复用既有 fund_allocate id=3 / engineering_treat-3（喜德 HP-25005，450 万），
# 不另建重复台账行。
FN902_ENGINEERING_ID = 4
FN902_FUND_ROW_ID_431 = 4
FN902_FUND_ROW_ID_432 = 5
FN903_ENGINEERING_ID = 5
FN903_FUND_ROW_ID = 6
FN777_FUND_ROW_ID = 3

PERIOD = "2026年第11期"


def event(
    time: str,
    kind: str,
    actor: str,
    detail: str,
    *,
    target: str = "",
    level: str = "info",
) -> dict[str, Any]:
    return {
        "时间": time,
        "类型": kind,
        "对象": target,
        "操作席/人": actor,
        "说明": detail,
        "级别": level,
    }


def _voucher(
    *,
    no: str,
    vtype: str,
    payment_no: str,
    project: str,
    engineering: str,
    amount: float | int | None,
    verified_amount: float | int | None,
    verify_status: str,
    register_time: str,
    actor: str,
    remark: str,
    verify_time: str | None = None,
    bank_ack: str = "",
    verify_request: str = "",
    reversal_original: str | None = None,
    verify_count: int = 0,
) -> dict[str, Any]:
    return {
        "凭证号": no,
        "凭证类型": vtype,
        "付款单号": payment_no,
        "项目编号": project,
        "关联工程": engineering,
        "金额": amount,
        "核验金额": verified_amount,
        "核验状态": verify_status,
        "银行回包号": bank_ack,
        "核对请求号": verify_request,
        "核对时间": verify_time,
        "核对次数": verify_count,
        "重复核对次数": 0,
        "冲正原凭证": reversal_original,
        "登记席位": actor,
        "登记时间": register_time,
        "备注": remark,
    }


def _settlement(
    *,
    credential_no: str,
    recovery_no: str,
    project: str,
    payment_no: str,
    voucher_no: str,
    engineering: str,
    hazard: str,
    amount: int,
    request_id: str,
    confirm_time: str,
    person: str,
    response_state: str,
    reversal_state: str = "无",
) -> dict[str, Any]:
    return {
        "结算凭据号": credential_no,
        "恢复凭据号": recovery_no,
        "项目编号": project,
        "付款单号": payment_no,
        "银行凭证号": voucher_no,
        "关联工程": engineering,
        "隐患点编号": hazard,
        "结算金额": amount,
        "确认请求号": request_id,
        "确认席位": "工程治理工作台",
        "确认人": person,
        "确认时间": confirm_time,
        "状态": "已结算",
        "回包状态": response_state,
        "恢复状态": "未恢复",
        "恢复次数": 0,
        "重复确认次数": 0,
        "冲销状态": reversal_state,
        "最后恢复时间": None,
    }


def build_receipt_cases() -> list[dict[str, Any]]:
    """返回 fund_receipt 集合的初始案件列表（每笔付款一个案件，凭证内嵌）。"""
    cases: list[dict[str, Any]] = []

    # ── 案件 1：FN-902 第11期第1笔 BR-431（15 万，BK-208 已核；BK-216 冲正待核；结算回包丢失）──
    cases.append(
        {
            "id": 1,
            "付款单号": "BR-431",
            "项目编号": "FN-902",
            "项目名称": "FN-902 映秀崩塌治理工程二期资金",
            "关联工程": f"engineering_treat-{FN902_ENGINEERING_ID}",
            "工程名称": "FN-902 映秀崩塌治理二期工程",
            "隐患点编号": "HP-25002",
            "期次": PERIOD,
            "期次序号": 1,
            "付款金额": 150000,
            "登记实到金额": 150000,
            "经办人": "马指挥",
            "登记席位": "资金登记工作台",
            "登记人": "马指挥",
            "登记日期": "2026-12-02",
            "fund_allocate_id": FN902_FUND_ROW_ID_431,
            "核验状态": "已核",
            "案件状态": "冲正待核",
            "主到账凭证号": "BK-208",
            "最新冲正凭证号": "BK-216",
            "结算凭据号": "JS-FN902-BK208-001",
            "恢复凭据号": "RC-FN902-BK208-7F3A9C",
            "备注说明": "BR-431 实际接到 15 万元，到账核对已返回 BK-208；工程结算回包在浏览器侧丢失，凭恢复凭据可回查原结算。",
            "vouchers": [
                _voucher(
                    no="BK-208",
                    vtype="到账回执",
                    payment_no="BR-431",
                    project="FN-902",
                    engineering=f"engineering_treat-{FN902_ENGINEERING_ID}",
                    amount=150000,
                    verified_amount=150000,
                    verify_status="已核",
                    register_time="2026-12-02T18:05:00",
                    actor="马指挥（资金登记席）",
                    remark="银行到账回执：FN-902 第11期第1笔付款实到 150000 元",
                    verify_time="2026-12-03T10:12:00",
                    bank_ack="BANK-ACK-BK208-20261203-1012",
                    verify_request="BREQ-20261203-BK208-001",
                    verify_count=1,
                ),
                _voucher(
                    no="BK-216",
                    vtype="冲正凭证",
                    payment_no="BR-431",
                    project="FN-902",
                    engineering=f"engineering_treat-{FN902_ENGINEERING_ID}",
                    amount=None,
                    verified_amount=None,
                    verify_status="待核",
                    register_time="2026-12-03T16:40:00",
                    actor="孙复核（另一席·资金复核席）",
                    remark="银行通知已撤销 BR-431 这笔 15 万元付款；冲正回单与可核金额尚未到达，尚无可核金额",
                    reversal_original="BK-208",
                ),
            ],
            "settlement": _settlement(
                credential_no="JS-FN902-BK208-001",
                recovery_no="RC-FN902-BK208-7F3A9C",
                project="FN-902",
                payment_no="BR-431",
                voucher_no="BK-208",
                engineering=f"engineering_treat-{FN902_ENGINEERING_ID}",
                hazard="HP-25002",
                amount=150000,
                request_id="EREQ-20261203-BK208-001",
                confirm_time="2026-12-03T11:05:00",
                person="徐工程（工程治理席）",
                response_state="丢失",
                reversal_state="冲正待核",
            ),
            "events": [
                event("2026-12-02T18:05:00", "到账登记", "马指挥（资金登记席）",
                      "登记 BR-431：FN-902 第11期第1笔付款，申报实到 150000 元，录入到账凭证 BK-208 提交银行核对", target="BR-431"),
                event("2026-12-03T10:12:00", "银行核对", "银行核对接口",
                      "BK-208 核对通过：银行回包确认实到 150000 元，回包号 BANK-ACK-BK208-20261203-1012",
                      target="BK-208"),
                event("2026-12-03T11:05:00", "工程确认结算", "徐工程（工程治理席）",
                      "凭已核银行凭证 BK-208 进入工程确认，按 150000 元计入实际工程结算；签发结算凭据 JS-FN902-BK208-001 与工程实到恢复凭据 RC-FN902-BK208-7F3A9C",
                      target="JS-FN902-BK208-001"),
                event("2026-12-03T11:05:00", "回包丢失", "浏览器",
                      "工程结算确认的 HTTP 回包在浏览器侧丢失；服务端事务已提交，结算事实成立，可凭恢复凭据回查",
                      target="JS-FN902-BK208-001", level="warn"),
                event("2026-12-03T16:40:00", "冲正补登记", "孙复核（另一席·资金复核席）",
                      "恢复前补报银行已撤销该笔款的冲正凭证 BK-216；BK-216 尚无可核金额，保持待核，不得按零到账处理",
                      target="BK-216", level="warn"),
            ],
        }
    )

    # ── 案件 2：FN-902 同一期第2笔 BR-432（18 万，BK-209 已核，结算正常）──
    cases.append(
        {
            "id": 2,
            "付款单号": "BR-432",
            "项目编号": "FN-902",
            "项目名称": "FN-902 映秀崩塌治理工程二期资金",
            "关联工程": f"engineering_treat-{FN902_ENGINEERING_ID}",
            "工程名称": "FN-902 映秀崩塌治理二期工程",
            "隐患点编号": "HP-25002",
            "期次": PERIOD,
            "期次序号": 2,
            "付款金额": 180000,
            "登记实到金额": 180000,
            "经办人": "马指挥",
            "登记席位": "资金登记工作台",
            "登记人": "马指挥",
            "登记日期": "2026-12-02",
            "fund_allocate_id": FN902_FUND_ROW_ID_432,
            "核验状态": "已核",
            "案件状态": "已核到账",
            "主到账凭证号": "BK-209",
            "最新冲正凭证号": None,
            "结算凭据号": "JS-FN902-BK209-002",
            "恢复凭据号": "RC-FN902-BK209-2D81E0",
            "备注说明": "FN-902 同一期第二笔付款，与 BR-431 独立登记、独立核验、独立结算。",
            "vouchers": [
                _voucher(
                    no="BK-209",
                    vtype="到账回执",
                    payment_no="BR-432",
                    project="FN-902",
                    engineering=f"engineering_treat-{FN902_ENGINEERING_ID}",
                    amount=180000,
                    verified_amount=180000,
                    verify_status="已核",
                    register_time="2026-12-02T18:10:00",
                    actor="马指挥（资金登记席）",
                    remark="银行到账回执：FN-902 第11期第2笔付款实到 180000 元",
                    verify_time="2026-12-03T10:20:00",
                    bank_ack="BANK-ACK-BK209-20261203-1020",
                    verify_request="BREQ-20261203-BK209-001",
                    verify_count=1,
                ),
            ],
            "settlement": _settlement(
                credential_no="JS-FN902-BK209-002",
                recovery_no="RC-FN902-BK209-2D81E0",
                project="FN-902",
                payment_no="BR-432",
                voucher_no="BK-209",
                engineering=f"engineering_treat-{FN902_ENGINEERING_ID}",
                hazard="HP-25002",
                amount=180000,
                request_id="EREQ-20261203-BK209-001",
                confirm_time="2026-12-03T11:10:00",
                person="徐工程（工程治理席）",
                response_state="正常",
            ),
            "events": [
                event("2026-12-02T18:10:00", "到账登记", "马指挥（资金登记席）",
                      "登记 BR-432：FN-902 第11期第2笔付款，申报实到 180000 元", target="BR-432"),
                event("2026-12-03T10:20:00", "银行核对", "银行核对接口",
                      "BK-209 核对通过：实到 180000 元", target="BK-209"),
                event("2026-12-03T11:10:00", "工程确认结算", "徐工程（工程治理席）",
                      "凭 BK-209 确认 180000 元计入工程结算，回包正常", target="JS-FN902-BK209-002"),
            ],
        }
    )

    # ── 对照案件 3：其他工程 FN-777 / 喜德 HP-25005 的凭证 BK-301，不能替 FN-902 认到账 ──
    cases.append(
        {
            "id": 3,
            "付款单号": "BR-403",
            "项目编号": "FN-777",
            "项目名称": "FN-777 喜德滑坡治理工程结算资金",
            "关联工程": "engineering_treat-3",
            "工程名称": "HP-25005 喜德滑坡治理工程",
            "隐患点编号": "HP-25005",
            "期次": "2026年第6期",
            "期次序号": 1,
            "付款金额": 4500000,
            "登记实到金额": 4500000,
            "经办人": "张地质",
            "登记席位": "资金登记工作台",
            "登记人": "张地质",
            "登记日期": "2026-06-01",
            "fund_allocate_id": FN777_FUND_ROW_ID,
            "核验状态": "已核",
            "案件状态": "已核到账",
            "主到账凭证号": "BK-301",
            "最新冲正凭证号": None,
            "结算凭据号": None,
            "恢复凭据号": None,
            "备注说明": "其他工程的银行凭证，钱款归属 FN-777/engineering_treat-3，禁止用于 FN-902 到账确认。",
            "vouchers": [
                _voucher(
                    no="BK-301",
                    vtype="到账回执",
                    payment_no="BR-403",
                    project="FN-777",
                    engineering="engineering_treat-3",
                    amount=4500000,
                    verified_amount=4500000,
                    verify_status="已核",
                    register_time="2026-06-01T09:00:00",
                    actor="张地质（资金登记席）",
                    remark="喜德滑坡治理工程结算款 450 万元到账回执",
                    verify_time="2026-06-01T15:30:00",
                    bank_ack="BANK-ACK-BK301-20260601-1530",
                    verify_request="BREQ-20260601-BK301-001",
                    verify_count=1,
                ),
            ],
            "settlement": None,
            "events": [
                event("2026-06-01T15:30:00", "银行核对", "银行核对接口",
                      "BK-301 核对通过：FN-777 实到 4500000 元，归属喜德工程", target="BK-301"),
            ],
        }
    )

    # ── 对照案件 4：FN-903 已核零元冲销样例（BK-220 到账 6 万，BK-221 已核冲正 6 万）──
    cases.append(
        {
            "id": 4,
            "付款单号": "BR-450",
            "项目编号": "FN-903",
            "项目名称": "FN-903 鲁甸泥石流防治工程资金",
            "关联工程": f"engineering_treat-{FN903_ENGINEERING_ID}",
            "工程名称": "FN-903 鲁甸龙头山泥石流防治工程",
            "隐患点编号": "HP-25003",
            "期次": "2026年第9期",
            "期次序号": 1,
            "付款金额": 60000,
            "登记实到金额": 60000,
            "经办人": "王监测",
            "登记席位": "资金登记工作台",
            "登记人": "王监测",
            "登记日期": "2026-11-10",
            "fund_allocate_id": FN903_FUND_ROW_ID,
            "核验状态": "已核",
            "案件状态": "已核冲销",
            "主到账凭证号": "BK-220",
            "最新冲正凭证号": "BK-221",
            "结算凭据号": "JS-FN903-BK220-003",
            "恢复凭据号": "RC-FN903-BK220-9A1102",
            "备注说明": "已核零元冲销：到账 60000 后银行确认全额冲正，净额为零；与「凭证待核、金额未知」严格区分。",
            "vouchers": [
                _voucher(
                    no="BK-220",
                    vtype="到账回执",
                    payment_no="BR-450",
                    project="FN-903",
                    engineering=f"engineering_treat-{FN903_ENGINEERING_ID}",
                    amount=60000,
                    verified_amount=60000,
                    verify_status="已核",
                    register_time="2026-11-10T10:00:00",
                    actor="王监测（资金登记席）",
                    remark="鲁甸泥石流防治工程首笔到账 60000 元",
                    verify_time="2026-11-10T14:00:00",
                    bank_ack="BANK-ACK-BK220-20261110-1400",
                    verify_request="BREQ-20261110-BK220-001",
                    verify_count=1,
                ),
                _voucher(
                    no="BK-221",
                    vtype="冲正凭证",
                    payment_no="BR-450",
                    project="FN-903",
                    engineering=f"engineering_treat-{FN903_ENGINEERING_ID}",
                    amount=60000,
                    verified_amount=60000,
                    verify_status="已核",
                    register_time="2026-11-12T09:00:00",
                    actor="孙复核（另一席·资金复核席）",
                    remark="银行确认全额冲正 BK-220 这笔 60000 元，冲销后实到净额为零",
                    verify_time="2026-11-12T15:20:00",
                    bank_ack="BANK-ACK-BK221-REV-20261112-1520",
                    verify_request="BREQ-20261112-BK221-001",
                    reversal_original="BK-220",
                    verify_count=1,
                ),
            ],
            "settlement": _settlement(
                credential_no="JS-FN903-BK220-003",
                recovery_no="RC-FN903-BK220-9A1102",
                project="FN-903",
                payment_no="BR-450",
                voucher_no="BK-220",
                engineering=f"engineering_treat-{FN903_ENGINEERING_ID}",
                hazard="HP-25003",
                amount=60000,
                request_id="EREQ-20261110-BK220-001",
                confirm_time="2026-11-10T16:00:00",
                person="徐工程（工程治理席）",
                response_state="正常",
                reversal_state="已核冲销",
            ),
            "events": [
                event("2026-11-10T14:00:00", "银行核对", "银行核对接口",
                      "BK-220 核对通过：实到 60000 元", target="BK-220"),
                event("2026-11-10T16:00:00", "工程确认结算", "徐工程（工程治理席）",
                      "凭 BK-220 确认 60000 元计入工程结算（历史事实保留）", target="JS-FN903-BK220-003"),
                event("2026-11-12T15:20:00", "冲正核对", "银行核对接口",
                      "BK-221 已核：银行确认全额冲正 60000 元，到账净额归零，标记为「已核冲销」而非待核零到账",
                      target="BK-221", level="warn"),
                event("2026-11-12T15:25:00", "结算冲销标记", "工程治理恢复凭据",
                      "原结算 JS-FN903-BK220-003 保留为当时已结算事实，附加已核冲销标记与扣减，不新增结算、不重复计数",
                      target="JS-FN903-BK220-003", level="warn"),
            ],
        }
    )

    return cases


def scenario_fund_rows() -> list[dict[str, Any]]:
    """追加到 fund_allocate 的 FN-902 等新台账行（字段与 FundAllocateService.LIST_FIELDS 对齐）。"""
    return [
        {
            "id": FN902_FUND_ROW_ID_431, "status": "已拨付", "pending": False, "abnormal": False,
            "项目名称": "FN-902 映秀崩塌治理工程二期·第11期付款（一）",
            "关联工程": f"engineering_treat-{FN902_ENGINEERING_ID}",
            "资金来源": "中央地质灾害防治专项资金", "申请金额": 15.0, "批准金额": 15.0,
            "到账金额": 15.0,
            "经办人": "马指挥", "登记日期": "2026-12-02",
            "备注说明": "BR-431 实到15万元（BK-208 银行已核）；BK-216 冲正待核，未确认前不冲减",
            "项目编号": "FN-902", "期次": PERIOD, "付款单号": "BR-431",
            "银行凭证号": "BK-208", "到账核验状态": "冲正待核", "冲正凭证号": "BK-216",
            "恢复凭据号": "RC-FN902-BK208-7F3A9C",
        },
        {
            "id": FN902_FUND_ROW_ID_432, "status": "已拨付", "pending": False, "abnormal": False,
            "项目名称": "FN-902 映秀崩塌治理工程二期·第11期付款（二）",
            "关联工程": f"engineering_treat-{FN902_ENGINEERING_ID}",
            "资金来源": "中央地质灾害防治专项资金", "申请金额": 18.0, "批准金额": 18.0,
            "到账金额": 18.0,
            "经办人": "马指挥", "登记日期": "2026-12-02",
            "备注说明": "BR-432 同期货款第二笔，实到18万元（BK-209 银行已核），独立结算",
            "项目编号": "FN-902", "期次": PERIOD, "付款单号": "BR-432",
            "银行凭证号": "BK-209", "到账核验状态": "已核到账", "冲正凭证号": None,
            "恢复凭据号": "RC-FN902-BK209-2D81E0",
        },
        {
            "id": FN903_FUND_ROW_ID, "status": "已拨付", "pending": False, "abnormal": True,
            "项目名称": "FN-903 鲁甸泥石流防治工程·首期款（已核冲销）",
            "关联工程": f"engineering_treat-{FN903_ENGINEERING_ID}",
            "资金来源": "省级地质灾害防治专项", "申请金额": 6.0, "批准金额": 6.0,
            "到账金额": 0.0,
            "经办人": "王监测", "登记日期": "2026-11-10",
            "备注说明": "BR-450 到账6万元经 BK-221 已核全额冲正，净额为零；属已核冲销，不是待核零到账",
            "项目编号": "FN-903", "期次": "2026年第9期", "付款单号": "BR-450",
            "银行凭证号": "BK-220", "到账核验状态": "已核冲销", "冲正凭证号": "BK-221",
            "恢复凭据号": "RC-FN903-BK220-9A1102",
        },
    ]


def scenario_engineering_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": FN902_ENGINEERING_ID, "status": "施工中", "pending": True, "abnormal": False,
            "关联隐患点": "HP-25002", "工程类型": "危岩体清除+主动防护网（二期）",
            "承建单位": "四川地质工程集团公司", "工程进度": "30%",
            "投资金额": 33.0, "监理单位": "四川省地质环境监测总站",
            "开工日期": "2026-11-20",
            "备注说明": "FN-902 二期资金同一期两笔付款 BR-431/BR-432；BR-431 的 BK-208 结算回包曾丢失，凭恢复凭据核对",
            "项目编号": "FN-902",
        },
        {
            "id": FN903_ENGINEERING_ID, "status": "施工中", "pending": True, "abnormal": True,
            "关联隐患点": "HP-25003", "工程类型": "泥石流拦挡坝+排导槽",
            "承建单位": "云南地质工程第二勘察院", "工程进度": "12%",
            "投资金额": 60.0, "监理单位": "云南省地质环境监测院",
            "开工日期": "2026-11-05",
            "备注说明": "FN-903 首期款发生已核全额冲销（BK-221），净额为零，需补充资金材料",
            "项目编号": "FN-903",
        },
    ]


def fresh_cases() -> list[dict[str, Any]]:
    """深拷贝种子案件，供 reset 使用，避免调用方污染模块级常量。"""
    return deepcopy(build_receipt_cases())
