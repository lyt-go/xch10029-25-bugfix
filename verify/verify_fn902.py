#!/usr/bin/env python3
"""FN-902 到账核验 / 工程实到恢复 —— 端到端演练与不变量核对（仅用标准库）。

演练顺序（对应任务书）：
  0. 重置为内置 FN-902 场景，核对初始事件链；
  1. BR-431 实到 15 万、BK-208 已核；BK-216 冲正凭证尚无可核金额 → 待补材料，
     工程不得把它当零到账；
  2. BK-208 的工程结算在浏览器侧丢包，但服务端已实际结算，RC/JS 恢复凭据可回查；
  3. 重复确认（同请求号 / 新请求号同凭证）只参与一次工程结算；
  4. 其他工程凭证 BK-301 不能替 FN-902 认到账；
  5. 银行回包超时 vs 旧冲正处理冲突，在独立临时案件上分别识别；
  6. 回到 FN-902：补登记 BK-216（幂等）→ 银行核验冲正 15 万 → 已核冲销、净额归零；
  7. 核对 BR-431 当时是否已实际结算（确认时间早于冲正登记），旧回执与冲正为何
     不会让一笔钱重复计数；
  8. 通用动作接口回归：无实到金额的「到账登记」不再把台账变成已拨付。

用法：
  python3 verify_fn902.py [BASE_URL]
默认 BASE_URL=http://127.0.0.1:8000
退出码 0 表示全部断言通过。
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")

PASS = 0
FAIL = 0
LINES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        LINES.append(f"  PASS  {name}" + (f" — {detail}" if detail else ""))
        print(f"[PASS] {name}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1
        LINES.append(f"  FAIL  {name} — {detail}")
        print(f"[FAIL] {name} — {detail}")


def call(method: str, path: str, body: dict | None = None, expect_json: bool = True):
    url = f"{BASE}{path}"
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        status = exc.code
    if not expect_json:
        return status, raw
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, {"_raw": raw}


def wait_health(retries: int = 30) -> None:
    for _ in range(retries):
        try:
            status, data = call("GET", "/api/health")
            if status == 200 and data.get("ok"):
                return
        except Exception:
            pass
        import time
        time.sleep(0.5)
    raise SystemExit(f"后端未就绪：{BASE}/api/health")


def main() -> int:
    wait_health()
    print(f"== FN-902 到账核验演练 against {BASE} ==\n")

    # ── 0. 重置场景 ──────────────────────────────────────────────────────────
    _, reset = call("POST", "/api/fund-receipt/reset", {})
    check("重置 FN-902 场景成功", reset.get("ok") is True, reset.get("message", ""))

    _, ov = call("GET", "/api/fund-receipt/overview?project=FN-902")
    fn_cases = {c["付款单号"]: c for c in ov["projects"][0]["付款单"]}
    check("FN-902 同一期有两笔付款 BR-431/BR-432",
          set(fn_cases) == {"BR-431", "BR-432"},
          f"实际：{sorted(fn_cases)}；期次：{ {k: v['期次'] for k,v in fn_cases.items()} }")
    same_period = fn_cases["BR-431"]["期次"] == fn_cases["BR-432"]["期次"]
    check("两笔付款属于同一期", same_period, fn_cases["BR-431"]["期次"])

    _, d431 = call("GET", "/api/fund-receipt/cases/BR-431")
    case = d431["case"]
    vouchers = {v["凭证号"]: v for v in case["vouchers"]}
    bk208 = vouchers["BK-208"]
    bk216 = vouchers["BK-216"]
    check("BR-431 实到 150000 元且 BK-208 已核",
          bk208["核验状态"] == "已核" and bk208["核验金额"] == 150000
          and case["付款金额"] == 150000,
          f"状态={bk208['核验状态']} 核验金额={bk208['核验金额']}")
    check("BK-216 是冲正凭证且尚无可核金额（待核）",
          bk216["凭证类型"] == "冲正凭证" and bk216["核验状态"] == "待核"
          and bk216["核验金额"] is None and bk216["金额"] is None,
          f"状态={bk216['核验状态']} 核验金额={bk216['核验金额']}")
    cls0 = d431["classification"]
    check("初始分类：BK-216 待核不把 BR-431 变成零到账（可用净额 150000）",
          cls0["当前可用净额"] == 150000 and cls0["案件状态"] == "冲正待核"
          and cls0["待核凭证"] == ["BK-216"],
          json.dumps(cls0, ensure_ascii=False))

    # 工程治理恢复凭据视图（engineering_treat-4 = FN-902）
    _, eng = call("GET", "/api/fund-receipt/engineering/engineering_treat-4/receipts")
    buckets = eng["buckets"]
    avail_nos = {i["凭证号"] for i in buckets["available"]}
    pending_nos = {i["凭证号"] for i in buckets["pending_material"]}
    rev_nos = {i["凭证号"] for i in buckets["verified_reversal"]}
    check("工程恢复视图：BK-208/BK-209 属可用款",
          {"BK-208", "BK-209"} <= avail_nos, f"available={sorted(avail_nos)}")
    check("工程恢复视图：BK-216 属待补材料而非零冲销",
          "BK-216" in pending_nos and "BK-216" not in rev_nos,
          f"pending={sorted(pending_nos)} reversed={sorted(rev_nos)}")
    check("工程汇总：两笔已结算凭证去重计数、金额 330000",
          eng["summary"]["结算凭据数"] == 2
          and eng["summary"]["去重到账凭证数"] == 2
          and eng["summary"]["历史已结算金额"] == 330000
          and eng["summary"]["重复计数检查"]["存在重复计数"] is False,
          json.dumps(eng["summary"], ensure_ascii=False))

    # ── 2. 丢包恢复：RC 凭据回查原结算 ─────────────────────────────────────
    rc = case["settlement"]["恢复凭据号"]
    js = case["settlement"]["结算凭据号"]
    confirm_time = case["settlement"]["确认时间"]
    bk216_time = bk216["登记时间"]
    check("种子记录：BK-208 工程结算已存在且回包状态为丢失",
          case["settlement"]["状态"] == "已结算" and case["settlement"]["回包状态"] == "丢失"
          and rc.startswith("RC-") and js.startswith("JS-"),
          f"{js} / {rc}")
    check("时间线：工程确认(11:05)早于 BK-216 补登记(16:40)",
          confirm_time < bk216_time, f"confirm={confirm_time} reversal_reg={bk216_time}")

    _, rec = call("POST", "/api/fund-receipt/settlements/recover", {"恢复凭据号": rc})
    check("用 RC 恢复原确认成功且指向同一结算",
          rec.get("ok") is True and rec.get("recovered") is True
          and rec["settlement"]["结算凭据号"] == js
          and rec["historical_fact"]["当时是否已实际结算"] is True
          and rec["historical_fact"]["结算金额"] == 150000,
          rec.get("message", ""))

    # ── 3. 重复确认幂等：同请求号重放 + 新请求号同凭证 ─────────────────────
    _, rep1 = call("POST", "/api/fund-receipt/settlements/confirm", {
        "银行凭证号": "BK-208", "项目编号": "FN-902",
        "确认请求号": "EREQ-20261203-BK208-001"})
    check("同一确认请求重放返回原结算（same_request）",
          rep1.get("ok") and rep1.get("code") == "SETTLEMENT_REPLAYED"
          and rep1["settlement"]["结算凭据号"] == js, rep1.get("code", ""))
    _, rep2 = call("POST", "/api/fund-receipt/settlements/confirm", {
        "银行凭证号": "BK-208", "项目编号": "FN-902",
        "确认请求号": "EREQ-REPEAT-NEW-0001"})
    check("同凭证换新请求号重复确认被幂等拦截",
          rep2.get("ok") and rep2.get("replayed") is True
          and rep2["settlement"]["结算凭据号"] == js
          and rep2["settlement"].get("重复确认次数", 0) >= 1,
          f"code={rep2.get('code')} repeats={rep2.get('settlement', {}).get('重复确认次数')}")
    _, slist = call("GET", "/api/fund-receipt/settlements?project=FN-902")
    bk208_settlements = [s for s in slist["items"] if s["银行凭证号"] == "BK-208"]
    check("BK-208 始终只有一条工程结算（只参与一次结算）",
          len(bk208_settlements) == 1 and bk208_settlements[0]["结算金额"] == 150000,
          f"count={len(bk208_settlements)}")

    # ── 4. 其他工程凭证不能替 FN-902 认到账 ───────────────────────────────
    _, cross = call("POST", "/api/fund-receipt/settlements/confirm", {
        "银行凭证号": "BK-301", "项目编号": "FN-902"})
    check("BK-301（FN-777 喜德工程）替 FN-902 确认被拒（归属不符）",
          cross.get("ok") is False and cross.get("code") == "VOUCHER_OWNERSHIP_MISMATCH",
          f"code={cross.get('code')} msg={cross.get('message', '')[:60]}")
    _, cross_v = call("POST", "/api/fund-receipt/vouchers", {
        "凭证号": "BK-208", "付款单号": "BR-403", "项目编号": "FN-777"})
    check("把 BK-208 登记到其他付款单被拒/识别为已有归属",
          cross_v.get("ok") is False and cross_v.get("code") in
          ("VOUCHER_OWNERSHIP_CONFLICT", "VOUCHER_EXISTS", "PAYMENT_EXISTS"),
          f"code={cross_v.get('code')}")
    _, d403 = call("GET", "/api/fund-receipt/cases/BR-403")
    check("原清单可回查：BK-301 钱款归属 FN-777/engineering_treat-3",
          d403["case"]["项目编号"] == "FN-777"
          and d403["trace"]["资金台账原清单行"]["付款单号"] == "BR-403"
          and d403["trace"]["工程治理"]["id"] == 3,
          "归属链路：" + " → ".join(d403["trace"]["归属链路"]))

    # ── 5. 超时与旧冲正冲突（独立临时案件，不污染 FN-902） ─────────────────
    _, reg9 = call("POST", "/api/fund-receipt/cases", {
        "付款单号": "BR-9001", "项目编号": "FN-9999",
        "项目名称": "临时冲突演练项目", "关联工程": "engineering_treat-1",
        "期次": "2026年第12期", "付款金额": 50000, "登记人": "演练席"})
    check("临时案件 BR-9001 登记成功", reg9.get("ok") is True, reg9.get("code", ""))
    call("POST", "/api/fund-receipt/vouchers", {
        "凭证号": "BK-9001", "凭证类型": "到账回执", "付款单号": "BR-9001", "金额": 50000})
    _, tout = call("POST", "/api/fund-receipt/vouchers/BK-9001/verify",
                   {"simulate_timeout": True, "request_id": "BREQ-TIMEOUT-9001"})
    check("银行回包超时被单独识别（BANK_TIMEOUT/核对超时）",
          tout.get("ok") is False and tout.get("code") == "BANK_TIMEOUT"
          and tout["voucher"]["核验状态"] == "核对超时", tout.get("code", ""))
    call("POST", "/api/fund-receipt/vouchers", {
        "凭证号": "BK-9002", "凭证类型": "冲正凭证", "付款单号": "BR-9001",
        "冲正原凭证": "BK-9001", "金额": 50000})
    _, rev9 = call("POST", "/api/fund-receipt/vouchers/BK-9002/verify", {"核验金额": 50000})
    check("旧冲正 BK-9002 银行核验完成", rev9.get("ok") is True and rev9["voucher"]["核验状态"] == "已核",
          rev9.get("code", ""))
    _, conflict = call("POST", "/api/fund-receipt/vouchers/BK-9001/verify",
                       {"request_id": "BREQ-RETRY-9001"})
    check("超时后的本次确认与旧冲正冲突被分别识别（不静默合并）",
          conflict.get("ok") is False and conflict.get("code") == "CONFIRM_VS_REVERSAL_CONFLICT"
          and conflict.get("current_confirmation", {}).get("凭证号") == "BK-9001"
          and conflict.get("prior_reversal", {}).get("凭证号") == "BK-9002",
          f"code={conflict.get('code')}")
    _, conf_settle = call("POST", "/api/fund-receipt/settlements/confirm",
                          {"银行凭证号": "BK-9001", "项目编号": "FN-9999"})
    check("冲突/已冲正凭证不能首次计入工程结算",
          conf_settle.get("ok") is False and conf_settle.get("code") in
          ("REVERSED_CONFLICT", "PENDING_BANK_VERIFICATION", "CONFIRM_VS_REVERSAL_CONFLICT"),
          conf_settle.get("code", ""))

    # 超时后无冲正的正常重试路径
    call("POST", "/api/fund-receipt/cases", {
        "付款单号": "BR-9002", "项目编号": "FN-9998", "关联工程": "engineering_treat-2",
        "付款金额": 30000, "登记人": "演练席"})
    call("POST", "/api/fund-receipt/vouchers", {
        "凭证号": "BK-9101", "凭证类型": "到账回执", "付款单号": "BR-9002", "金额": 30000})
    call("POST", "/api/fund-receipt/vouchers/BK-9101/verify", {"simulate_timeout": True})
    _, retry_ok = call("POST", "/api/fund-receipt/vouchers/BK-9101/verify", {"核验金额": 30000})
    check("超时后真实银行核对重试成功",
          retry_ok.get("ok") is True and retry_ok["voucher"]["核验状态"] == "已核"
          and retry_ok["voucher"]["核验金额"] == 30000, retry_ok.get("code", ""))
    _, s9101 = call("POST", "/api/fund-receipt/settlements/confirm",
                   {"银行凭证号": "BK-9101", "项目编号": "FN-9998", "request_id": "EREQ-9101-1"})
    check("超时恢复后工程确认成功并签发恢复凭据",
          s9101.get("ok") is True and s9101.get("code") == "SETTLED"
          and s9101["settlement"]["恢复凭据号"].startswith("RC-"), s9101.get("code", ""))

    # ── 6. 回到 FN-902：补登记 BK-216（幂等）→ 银行核验冲正 15 万 ──────────
    _, reg216 = call("POST", "/api/fund-receipt/vouchers", {
        "凭证号": "BK-216", "凭证类型": "冲正凭证", "付款单号": "BR-431",
        "冲正原凭证": "BK-208", "登记席位": "另一席·资金复核席",
        "备注": "演练中再次补登记同一冲正凭证"})
    check("BK-216 重复补登记幂等返回原凭证（不产生第二条）",
          reg216.get("ok") is True and reg216.get("duplicate") is True
          and reg216["voucher"]["凭证号"] == "BK-216", reg216.get("code", ""))
    _, verify216 = call("POST", "/api/fund-receipt/vouchers/BK-216/verify",
                        {"核验金额": 150000, "request_id": "BREQ-20261203-BK216-1"})
    check("BK-216 经银行核验为 150000 全额冲正",
          verify216.get("ok") is True and verify216["voucher"]["核验状态"] == "已核"
          and verify216["voucher"]["核验金额"] == 150000, verify216.get("code", ""))
    cls1 = verify216["classification"]
    check("BR-431 分类变为「已核冲销」、可用净额归零（可辨认，区别于待核）",
          cls1["案件状态"] == "已核冲销" and cls1["全额冲销"] is True
          and cls1["当前可用净额"] == 0 and cls1["已核冲销金额"] == 150000,
          json.dumps(cls1, ensure_ascii=False))

    _, eng2 = call("GET", "/api/fund-receipt/engineering/engineering_treat-4/receipts")
    b2 = eng2["buckets"]
    check("冲正后 BK-216 与 BK-208 归入已核冲销桶，BK-209 仍在可用款",
          "BK-216" in {i["凭证号"] for i in b2["verified_reversal"]}
          and "BK-208" in {i["凭证号"] for i in b2["verified_reversal"]}
          and "BK-209" in {i["凭证号"] for i in b2["available"]}
          and not b2["pending_material"],
          f"rev={[i['凭证号'] for i in b2['verified_reversal']]} "
          f"avail={[i['凭证号'] for i in b2['available']]} "
          f"pending={[i['凭证号'] for i in b2['pending_material']]}")
    summ = eng2["summary"]
    check("工程汇总：历史结算仍按 BK-208/BK-209 各一次=330000；已核冲销 150000；当前可用 180000",
          summ["历史已结算金额"] == 330000 and summ["已核冲销金额"] == 150000
          and summ["当前可用净额"] == 180000
          and summ["重复计数检查"]["存在重复计数"] is False,
          json.dumps(summ, ensure_ascii=False))

    # ── 7. 恢复原确认：当时确实已结算；旧回执+冲正不重复计数 ───────────────
    _, rec2 = call("POST", "/api/fund-receipt/settlements/recover",
                   {"银行凭证号": "BK-208"})
    s208 = rec2["settlement"]
    check("再次恢复 BK-208 原结算：确认时间/金额保持历史事实不变",
          rec2.get("ok") and s208["结算凭据号"] == js and s208["确认时间"] == confirm_time
          and s208["结算金额"] == 150000 and s208["冲销状态"] == "已核冲销"
          and s208["恢复次数"] >= 2,
          f"恢复次数={s208.get('恢复次数')} 冲销状态={s208.get('冲销状态')}")
    _, rep_after = call("POST", "/api/fund-receipt/settlements/confirm",
                        {"银行凭证号": "BK-208", "项目编号": "FN-902",
                         "确认请求号": "EREQ-AFTER-REVERSAL"})
    check("冲正后重复确认 BK-208 仍幂等返回原结算，不新增、不复活为可用款",
          rep_after.get("ok") and rep_after.get("replayed") is True
          and rep_after["settlement"]["结算凭据号"] == js, rep_after.get("code", ""))
    _, slist2 = call("GET", "/api/fund-receipt/settlements?project=FN-902")
    fn_sett = [s for s in slist2["items"] if s["项目编号"] == "FN-902"]
    check("FN-902 结算记录恰为 BK-208、BK-209 各一条（BK-216 无结算）",
          sorted(s["银行凭证号"] for s in fn_sett) == ["BK-208", "BK-209"],
          str([(s["银行凭证号"], s["结算金额"]) for s in fn_sett]))
    check("全局去重检查通过：无同一凭证多条结算",
          slist2["double_count"]["存在重复计数"] is False
          and slist2["double_count"]["重复计数凭证"] == {})

    # 资金工作台原清单与工程详情关联同一银行凭证
    _, fund_list = call("GET", "/api/fund_allocate?size=200")
    f4 = next(r for r in fund_list["items"] if r["id"] == 4)
    check("资金台账 BR-431 行关联同一凭证 BK-208 且核验状态同步为已核冲销",
          f4.get("付款单号") == "BR-431" and f4.get("银行凭证号") == "BK-208"
          and f4.get("到账核验状态") == "已核冲销" and f4["status"] == "已拨付",
          f"status={f4['status']} 核验={f4.get('到账核验状态')} 到账金额={f4.get('到账金额')}")
    _, eng_page = call("GET", "/api/engineering_treat/4")
    check("工程治理台账 FN-902 工程行可回查", eng_page["项目编号"] == "FN-902" and eng_page["id"] == 4)

    # ── 7b. 任务书规定顺序的完整演练（drill 起点：银行核对已收到、未确认、未补冲正） ──
    print("\n-- 规定顺序演练：银行核对 → 工程确认(丢包) → 补登记冲正 → 核验冲正 → 恢复原确认 --")
    _, dr = call("POST", "/api/fund-receipt/reset", {"mode": "drill"})
    check("drill 起点重置成功", dr.get("ok") is True)
    _, d0 = call("GET", "/api/fund-receipt/cases/BR-431")
    c0 = d0["case"]
    check("drill 起点：BR-431 仅有已核 BK-208(150000)，无结算、无 BK-216",
          c0["settlement"] is None
          and [v["凭证号"] for v in c0["vouchers"]] == ["BK-208"]
          and c0["vouchers"][0]["核验状态"] == "已核"
          and c0["vouchers"][0]["核验金额"] == 150000
          and d0["classification"]["当前可用净额"] == 150000,
          f"vouchers={[v['凭证号'] for v in c0['vouchers']]} settlement={c0['settlement']}")

    # 进入工程确认；服务端按演练标记记录回包丢失。脚本刻意不使用本次响应里的凭据，
    # 模拟浏览器只看到丢包、稍后从到账详情页恢复。
    _, confirm_lost = call("POST", "/api/fund-receipt/settlements/confirm", {
        "银行凭证号": "BK-208", "项目编号": "FN-902", "关联工程": "engineering_treat-4",
        "request_id": "DRILL-REQ-BK208-1", "simulate_response_loss": True})
    check("工程确认在服务端实际提交成功（尽管回包模拟丢失）",
          confirm_lost.get("ok") is True and confirm_lost.get("code") == "SETTLED"
          and confirm_lost["settlement"]["结算金额"] == 150000,
          confirm_lost.get("code", ""))

    _, d1 = call("GET", "/api/fund-receipt/cases/BR-431")
    s_drill = d1["case"]["settlement"]
    rc_drill = s_drill["恢复凭据号"]
    js_drill = s_drill["结算凭据号"]
    confirm_at = s_drill["确认时间"]
    check("详情页可见丢失回包对应的结算与 RC 恢复凭据",
          s_drill["回包状态"] == "丢失" and rc_drill.startswith("RC-") and js_drill.startswith("JS-"),
          f"{js_drill} / {rc_drill} / 回包={s_drill['回包状态']}")

    _, rec_drill = call("POST", "/api/fund-receipt/settlements/recover", {"恢复凭据号": rc_drill})
    check("丢包后用 RC 恢复：确认当时已实际结算 150000 元",
          rec_drill.get("ok") and rec_drill["settlement"]["结算凭据号"] == js_drill
          and rec_drill["historical_fact"]["当时是否已实际结算"] is True
          and rec_drill["historical_fact"]["结算金额"] == 150000,
          rec_drill.get("message", "")[:80])

    _, reg216_d = call("POST", "/api/fund-receipt/vouchers", {
        "凭证号": "BK-216", "凭证类型": "冲正凭证", "付款单号": "BR-431",
        "冲正原凭证": "BK-208", "登记席位": "另一席·资金复核席"})
    check("演练中补登记 BK-216（无金额）成功且保持待核",
          reg216_d.get("ok") and reg216_d.get("code") == "VOUCHER_REGISTERED",
          reg216_d.get("code", ""))
    _, d2 = call("GET", "/api/fund-receipt/cases/BR-431")
    bk216_d = next(v for v in d2["case"]["vouchers"] if v["凭证号"] == "BK-216")
    reversal_registered_at = bk216_d["登记时间"]
    check("BK-216 尚无可核金额 → 待补材料，BR-431 可用净额仍为 150000（未被当零）",
          bk216_d["核验状态"] == "待核" and bk216_d["核验金额"] is None
          and d2["classification"]["当前可用净额"] == 150000
          and [i["凭证号"] for i in d2["buckets"]["pending_material"]] == ["BK-216"],
          json.dumps(d2["classification"], ensure_ascii=False))

    _, v216 = call("POST", "/api/fund-receipt/vouchers/BK-216/verify", {"核验金额": 150000})
    check("银行核验 BK-216 冲正 15 万 → BR-431 变为已核冲销、净额零",
          v216.get("ok") and v216["classification"]["案件状态"] == "已核冲销"
          and v216["classification"]["当前可用净额"] == 0, v216.get("code", ""))

    _, rec_drill2 = call("POST", "/api/fund-receipt/settlements/recover", {"银行凭证号": "BK-208"})
    s_after = rec_drill2["settlement"]
    check("冲正后恢复原确认：原结算凭据/确认时间/金额不变（历史事实），带已核冲销标记",
          s_after["结算凭据号"] == js_drill and s_after["确认时间"] == confirm_at
          and s_after["结算金额"] == 150000 and s_after["冲销状态"] == "已核冲销",
          f"确认时间 {confirm_at}，冲销={s_after['冲销状态']}")
    check("时序成立：工程确认早于 BK-216 补登记（它当时确已实际结算）",
          confirm_at <= reversal_registered_at,
          f"confirm={confirm_at} <= reversal_register={reversal_registered_at}")

    _, slist_d = call("GET", "/api/fund-receipt/settlements?project=FN-902")
    bk208_d = [s for s in slist_d["items"] if s["银行凭证号"] == "BK-208"]
    bk216_settled = [s for s in slist_d["items"] if s["银行凭证号"] == "BK-216"]
    check("演练后 BK-208 仍只有一条结算；BK-216 冲正凭证从不产生结算（不重复计数）",
          len(bk208_d) == 1 and bk208_d[0]["结算金额"] == 150000 and not bk216_settled
          and slist_d["double_count"]["存在重复计数"] is False,
          f"BK208结算数={len(bk208_d)} BK216结算数={len(bk216_settled)}")

    # 恢复内置 seed 事件链，便于后续人工/浏览器查看初始现场
    call("POST", "/api/fund-receipt/reset", {"mode": "seed"})

    # ── 8. 通用动作接口回归（修复 NameError 与无金额→已拨付） ──────────────
    status, action_resp = call("POST", "/api/fund_allocate/2/actions", {"action": "到账登记"})
    check("通用动作接口不再 500（router ok 修复）", status == 200 and action_resp.get("ok") is not None,
          f"http={status}")
    _, fund2_after = call("GET", "/api/fund_allocate/2")
    check("无实到金额的到账登记：台账停在「待到账核验」而非「已拨付」",
          fund2_after["status"] == "待到账核验", f"实际状态={fund2_after['status']}")

    print("\n" + "=" * 70)
    print(f"演练结果：{PASS} 通过 / {FAIL} 失败")
    print("=" * 70)
    if FAIL:
        print("\n失败项：")
        for line in LINES:
            if "FAIL" in line:
                print(line)
        return 1
    print("全部不变量核对通过：")
    print("  · 无银行确认的金额保持待核（BK-216 初始无可核金额）")
    print("  · 已核全额冲销可辨认（BK-216 核验后 BR-431 净额归零）")
    print("  · BK-208 丢包前服务端已实际结算，RC 凭据可恢复原确认")
    print("  · 同一到账凭证重复确认只结算一次；冲正只扣减不新增计数")
    print("  · 其他工程凭证 BK-301 不能替 FN-902 认到账；原清单可回查归属")
    print("  · 银行回包超时与旧冲正冲突分别识别")
    return 0


if __name__ == "__main__":
    sys.exit(main())
