# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 资金到账核验与工程实到恢复（FN-902 修复）

修复前，资金拨付的「到账登记」不校验实到金额与银行凭证，空金额也会把台账直接置为「已拨付」，
工程治理读到的金额与办理状态对不上；动作路由还存在 `ok` 未定义导致所有动作 500 的缺陷。

修复后建立了独立的到账核验领域（`app/services/receipt_domain.py`，集合 `fund_receipt`），
并在 `app/scenario.py` 内置 FN-902 事件链：

| 编号 | 含义 | 初始状态 |
| --- | --- | --- |
| FN-902 | 资金项目编号（映秀崩塌治理二期，engineering_treat-4 / HP-25002） | 同一期 2026年第11期两笔付款 |
| BR-431 | 第1笔付款登记单 | 实到 150000 元，BK-208 银行已核；工程结算 JS-FN902-BK208-001 已提交但浏览器丢包，恢复凭据 RC-FN902-BK208-7F3A9C |
| BR-432 | 同期货款第2笔 | 180000 元，BK-209 已核，结算正常 |
| BK-208 | BR-431 的银行到账回执 | 已核 150000 |
| BK-216 | 另一席补报的银行冲正凭证 | 尚无可核金额，`待核/待补材料`，不得当零到账 |
| BK-301 / BR-403 / FN-777 | 对照：喜德 HP-25005（engineering_treat-3）的其他工程凭证 | 已核 4500000，不能替 FN-902 认到账 |
| BK-220/BK-221 · BR-450 · FN-903 | 对照：已核零元冲销样例 | 到账 60000 后全额已核冲正，净额为零 |

核心规则：

1. **到账登记不再无条件「已拨付」**：无银行已核金额时台账进入新状态「待到账核验」；
   银行核对通过后才投影为「已拨付」，金额（万元口径）与状态一致。
2. **银行凭证归属唯一**：凭证必须绑定付款单与项目编号；跨项目凭证确认返回
   `VOUCHER_OWNERSHIP_MISMATCH`，原清单（fund_allocate 行的 项目编号/期次/付款单号/银行凭证号）
   与 `trace.归属链路` 可回查钱款归属。
3. **结算按到账凭证号幂等**：同一 BK 凭证无论确认请求重复多少次、回包是否丢失，
   只产生一条工程结算；重复确认返回原 `JS/RC` 凭据（`SETTLEMENT_REPLAYED` /
   `SETTLEMENT_ALREADY_CONFIRMED`）。
4. **三分桶恢复凭据视图**：`可用款`（银行已核到账）、`已核冲销`（银行已核冲正、净额归零或扣减，
   可辨认）、`待补材料`（凭证已登记但金额未确认/超时）。待核金额绝不按零到账处理；
   冲正只扣减、不新增结算，因此旧回执与冲正不会让一笔钱重复计数。
5. **超时与冲突分别识别**：银行核对支持 `simulate_timeout`（`BANK_TIMEOUT`/核对超时）；
   超时后的本次确认若与已处理的旧冲正冲突，返回 `CONFIRM_VS_REVERSAL_CONFLICT`，
   携带 `current_confirmation` 与 `prior_reversal` 两组信息。

专用接口（`app/routers/receipt.py`，前缀 `/api/fund-receipt`）：

```text
GET  /overview[?project=&engineering=]        项目总览与三分桶、去重检查
GET  /cases                                   付款案件列表
POST /cases                                   登记付款单 BR-*
GET  /cases/{payment_no}                     案件详情（分类/桶/归属链）
GET  /by-voucher/{voucher_no}                 按银行凭证反查案件
POST /vouchers                                补登记银行凭证 BK-*（冲正金额可缺省）
GET  /vouchers/{voucher_no}
POST /vouchers/{voucher_no}/verify            银行实到核验（{核验金额, simulate_timeout, request_id}）
POST /settlements/confirm                     工程确认结算（按银行凭证号幂等）
POST /settlements/recover                     用 RC/JS/凭证号恢复丢失回包的原确认
GET  /settlements[?project=]
GET  /engineering/{treat_ref}/receipts       工程治理到账详情（三分桶+汇总）
POST /reset                                   重置场景；body/query mode=seed|drill
```

通用动作入口同样已接通：`POST /api/fund_allocate/{id}/actions` 的 `到账登记`、`银行核对`
（可带 `values`），以及 `POST /api/engineering_treat/{id}/actions` 的 `工程确认结算`、`恢复实到凭据`。

前端：

- 新增页面 `frontend/src/views/ReceiptDetailView.vue` 与组件 `src/components/BucketPanel.vue`，
  路由 `/receipt/:paymentNo?`、`/voucher/:voucherNo`，导航新增「到账核验恢复」。
- 资金拨付工作台每行有「到账详情」（按付款单号），工程治理工作台每行有「到账凭据」（按工程），
  两个入口与详情页读取的是同一份银行凭证数据。
- 页面可完成：银行核对（含超时模拟、冲正核验金额录入）、补登记冲正、工程确认（含模拟回包丢失）、
  RC 恢复、重复确认演练，并展示三分桶、归属链与事件时间线（关键元素带 `data-testid`）。

端到端核对：

```bash
bash verify/run_e2e.sh                 # 自动起临时后端，49 项断言
python3 verify/verify_fn902.py http://127.0.0.1:8000
```

演练顺序（与任务要求一致）：重置到 drill 起点 → 凭 BK-208（已核 15 万）进入工程确认并模拟回包丢失
→ 从详情页用 RC 恢复原结算（确认当时已实际结算）→ 补登记 BK-216（无可核金额，保持待核）
→ 银行核验 BK-216 冲正 15 万（BR-431 变为已核冲销、净额 0）→ 再次恢复原确认并核对去重。
