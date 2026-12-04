<template>
  <section class="page receipt-page" data-testid="receipt-page">
    <header class="page-head">
      <div>
        <h2>到账核验与工程实到恢复</h2>
        <p class="page-desc">
          资金登记工作台与工程治理到账详情共用同一份银行凭证：银行实到核验通过后才计入工程结算；
          可用款、已核冲销、待补材料三分，恢复凭据（RC/JS）可找回丢失回包对应的原确认。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/fund_allocate">资金拨付工作台</RouterLink>
        <RouterLink class="btn" to="/engineering_treat">工程治理工作台</RouterLink>
        <button class="btn" type="button" data-testid="reset-drill" :disabled="busy === 'reset-drill'" @click="resetDrill">
          演练起点（确认前）
        </button>
        <button class="btn ghost" type="button" data-testid="reset-scenario" :disabled="busy === 'reset'" @click="resetScenario">
          重置 FN-902 场景
        </button>
      </div>
    </header>

    <p v-if="loading" class="status-legend" role="status">正在读取到账核验数据…</p>
    <p v-else-if="loadError" class="error-text" role="alert" data-testid="receipt-load-error">{{ loadError }}</p>

    <template v-else>
      <div v-if="notice" class="receipt-notice" :class="notice.ok ? 'ok' : 'bad'" data-testid="receipt-message" role="status">
        <strong>{{ notice.ok ? '操作成功' : '已拦截/待处理' }}（{{ notice.code || 'RESULT' }}）：</strong>
        {{ notice.text }}
      </div>

      <!-- ══════════ 总览模式 ══════════ -->
      <template v-if="mode === 'overview' && overview">
        <div class="stat-row">
          <article class="stat-card"><span class="stat-label">核验案件（付款单）</span><strong class="stat-value">{{ ovSummary.cases }}</strong></article>
          <article class="stat-card"><span class="stat-label">可用款（已核到账）</span><strong class="stat-value">{{ formatYuan(ovSummary.available) }}</strong></article>
          <article class="stat-card"><span class="stat-label">已核冲销金额</span><strong class="stat-value reversal-text">{{ formatYuan(ovSummary.reversed) }}</strong></article>
          <article class="stat-card"><span class="stat-label">待补材料凭证</span><strong class="stat-value pending-text">{{ ovSummary.pending }}</strong></article>
        </div>

        <BucketPanel :buckets="bucketData" />

        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>项目编号</th><th>项目名称</th><th>期次</th><th>付款单</th><th>付款金额</th><th>案件状态</th><th>主分类</th><th>到账详情</th></tr>
            </thead>
            <tbody>
              <template v-for="project in overview.projects" :key="project.项目编号">
                <tr v-for="pay in project.付款单" :key="pay.付款单号" :data-testid="`overview-row-${pay.付款单号}`">
                  <td>{{ project.项目编号 }}</td>
                  <td>{{ project.项目名称 }}</td>
                  <td>{{ pay.期次 || '—' }}</td>
                  <td><strong>{{ pay.付款单号 }}</strong></td>
                  <td>{{ formatYuan(pay.付款金额) }}</td>
                  <td><span class="badge" :class="badgeClass(pay.案件状态)">{{ pay.案件状态 }}</span></td>
                  <td><span class="badge" :class="`bucket-${pay.主分类}`">{{ bucketLabel(pay.主分类) }}</span></td>
                  <td>
                    <RouterLink class="link" :to="`/receipt/${encodeURIComponent(pay.付款单号)}`"
                      :data-testid="`overview-case-${pay.付款单号}`">打开到账详情</RouterLink>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
      </template>

      <!-- ══════════ 工程治理视图 ══════════ -->
      <template v-else-if="mode === 'engineering' && eng">
        <div class="credential-head card-panel">
          <div>
            <h3 data-testid="engineering-title">工程到账凭据：{{ engEngineeringName }}</h3>
            <p class="page-desc">
              工程引用：<code>{{ engineeringRef }}</code>
              ｜关联隐患点：{{ eng.cases[0]?.隐患点编号 || '—' }}
              ｜承建：{{ engContractor }}
            </p>
          </div>
          <RouterLink v-if="eng.cases.length" class="btn primary"
            :to="`/receipt/${encodeURIComponent(eng.cases[0]?.付款单号 || '')}`">
            打开首笔到账详情
          </RouterLink>
        </div>

        <div class="stat-row">
          <article class="stat-card"><span class="stat-label">历史已结算（按凭证去重）</span><strong class="stat-value">{{ formatYuan(eng.summary.历史已结算金额) }}</strong></article>
          <article class="stat-card"><span class="stat-label">已核冲销</span><strong class="stat-value reversal-text">{{ formatYuan(eng.summary.已核冲销金额) }}</strong></article>
          <article class="stat-card"><span class="stat-label">当前可用净额</span><strong class="stat-value available-text">{{ formatYuan(eng.summary.当前可用净额) }}</strong></article>
          <article class="stat-card"><span class="stat-label">待补材料凭证</span><strong class="stat-value pending-text">{{ eng.summary.待补材料凭证数 }}</strong></article>
        </div>
        <p class="legend-note" data-testid="double-count-check">
          去重检查：结算记录 {{ Number(eng.summary.重复计数检查['结算记录数'] ?? 0) }} 条 ／ 去重到账凭证
          {{ eng.summary.去重到账凭证数 }} 个 ／ 重复计数：{{ eng.summary.重复计数检查['存在重复计数'] ? '是（异常）' : '否' }}。
          {{ String(eng.summary.重复计数检查['计数规则'] ?? '') }}
        </p>

        <BucketPanel :buckets="bucketData" />

        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>付款单</th><th>项目</th><th>期次</th><th>金额</th><th>案件状态</th><th>主凭证</th><th>恢复凭据</th><th>详情</th></tr></thead>
            <tbody>
              <tr v-for="c in eng.cases" :key="c.付款单号" :data-testid="`eng-row-${c.付款单号}`">
                <td><strong>{{ c.付款单号 }}</strong></td>
                <td>{{ c.项目编号 }}</td>
                <td>{{ c.期次 }}</td>
                <td>{{ formatYuan(c.付款金额) }}</td>
                <td><span class="badge" :class="badgeClass(c.案件状态)">{{ c.案件状态 }}</span></td>
                <td>{{ c.主到账凭证号 || '—' }}</td>
                <td class="mono">{{ c.恢复凭据号 || '—' }}</td>
                <td><RouterLink class="link" :to="`/receipt/${encodeURIComponent(c.付款单号)}`" :data-testid="`eng-case-${c.付款单号}`">到账详情</RouterLink></td>
              </tr>
              <tr v-if="!eng.cases.length"><td colspan="8" class="empty-state">该工程暂无到账核验案件</td></tr>
            </tbody>
          </table>
        </div>
      </template>

      <!-- ══════════ 单笔付款到账详情 ══════════ -->
      <template v-else-if="mode === 'case' && detail && currentCase">
        <div class="case-head card-panel" data-testid="case-head">
          <div class="case-head-main">
            <div class="code-row">
              <span class="code-chip" data-testid="payment-no">付款单 {{ currentCase.付款单号 }}</span>
              <span class="code-chip" data-testid="project-code">项目 {{ currentCase.项目编号 }}</span>
              <span class="code-chip">期次 {{ currentCase.期次 || '—' }}</span>
              <span class="badge" :class="badgeClass(currentCase.案件状态)" data-testid="payment-status">{{ currentCase.案件状态 }}</span>
            </div>
            <h3>{{ currentCase.项目名称 }}</h3>
            <p class="page-desc">
              关联工程：
              <RouterLink class="link" :to="`/receipt?engineering=${encodeURIComponent(currentCase.关联工程)}`">{{ currentCase.关联工程 }}</RouterLink>
              （{{ currentCase.工程名称 || '工程治理台账' }}）｜隐患点 {{ currentCase.隐患点编号 || '—' }}
              ｜登记人 {{ currentCase.登记人 || currentCase.经办人 || '—' }} ｜登记日期 {{ currentCase.登记日期 || '—' }}
            </p>
            <p class="amount-line">
              付款金额 <strong>{{ formatYuan(currentCase.付款金额) }}</strong>
              （{{ formatWanFromYuan(currentCase.付款金额) }}）
              ｜分类净额 <strong :class="netClass">{{ formatYuan(classification?.当前可用净额) }}</strong>
              ｜已核到账 {{ formatYuan(classification?.已核到账金额) }}
              ｜已核冲销 {{ formatYuan(classification?.已核冲销金额) }}
            </p>
            <p v-if="currentCase.备注说明" class="remark-line">备注：{{ currentCase.备注说明 }}</p>
          </div>
          <div class="trace-chain" data-testid="trace-chain">
            <span class="trace-title">钱款归属回查链</span>
            <ol>
              <li v-for="(link, i) in trace?.归属链路 || []" :key="i">{{ link }}</li>
            </ol>
          </div>
        </div>

        <div class="detail-grid">
          <div class="detail-main">
            <!-- 工程实到恢复凭据 -->
            <section class="card-panel credential-panel" data-testid="credential-panel">
              <h4>工程实到恢复凭据</h4>
              <template v-if="settlement">
                <div class="credential-grid">
                  <div><span>结算凭据号</span><strong class="mono" data-testid="settlement-credential">{{ settlement.结算凭据号 }}</strong></div>
                  <div><span>恢复凭据号（RC）</span><strong class="mono rc-token" data-testid="recovery-credential">{{ settlement.恢复凭据号 }}</strong></div>
                  <div><span>结算银行凭证</span><strong class="mono">{{ settlement.银行凭证号 }}</strong></div>
                  <div><span>结算金额</span><strong>{{ formatYuan(settlement.结算金额) }}</strong></div>
                  <div><span>工程确认时间</span><strong class="mono">{{ settlement.确认时间 }}</strong></div>
                  <div><span>浏览器回包</span>
                    <span class="badge" :class="settlement.回包状态 === '丢失' ? 'badge-回包丢失' : 'badge-已核'">
                      {{ settlement.回包状态 === '丢失' ? '回包丢失（服务端已结算）' : '回包正常' }}
                    </span>
                  </div>
                  <div><span>冲销状态</span><span class="badge" :class="badgeClass(settlement.冲销状态 || '无')">{{ settlement.冲销状态 || '无' }}</span></div>
                  <div><span>恢复次数 / 重复确认拦截</span><strong>{{ settlement.恢复次数 ?? 0 }} ／ {{ settlement.重复确认次数 ?? 0 }}</strong></div>
                </div>
                <div class="action-row">
                  <button class="btn primary" type="button" data-testid="recover-confirm" :disabled="busy === 'recover'" @click="recoverSettlement">
                    {{ busy === 'recover' ? '恢复中…' : '恢复原确认（凭 RC 回查）' }}
                  </button>
                  <input v-model="confirmRequestId" class="inline-input" placeholder="重复确认请求号（可留空，按凭证幂等）" data-testid="repeat-request-id" />
                  <button class="btn" type="button" data-testid="repeat-confirm" :disabled="busy === 'confirm'" @click="repeatConfirm">
                    重复确认演练（同凭证只结算一次）
                  </button>
                </div>
                <p class="hint-text">
                  回包丢失不等于未结算：服务端在 {{ settlement.确认时间 }} 已凭 {{ settlement.银行凭证号 }} 提交结算事务；
                  用 RC/JS 凭据或银行凭证号即可恢复原确认，重复请求由凭证号幂等拦截。
                </p>
              </template>
              <template v-else>
                <p class="hint-text">该付款单尚未进入工程确认。只有银行凭证「已核」且金额大于 0 时才能确认计入实际工程结算。</p>
                <div class="action-row">
                  <input v-model="confirmRequestId" class="inline-input" placeholder="工程确认请求号（幂等键，可留空自动生成）" data-testid="confirm-request-id" />
                  <label class="check-line"><input type="checkbox" v-model="simulateLoss" data-testid="simulate-loss" /> 模拟结算回包丢失</label>
                  <button class="btn primary" type="button" data-testid="engineering-confirm" :disabled="busy === 'confirm' || !primaryCredit" @click="confirmEngineering">
                    {{ busy === 'confirm' ? '确认中…' : `进入工程确认（凭 ${primaryCredit?.凭证号 || '已核凭证'}）` }}
                  </button>
                </div>
              </template>
            </section>

            <!-- 三分桶 -->
            <BucketPanel :buckets="bucketData" />

            <!-- 银行凭证 -->
            <section class="card-panel">
              <h4>关联银行凭证（资金工作台与工程详情读同一份）</h4>
              <div class="table-scroll">
                <table class="data-table voucher-table">
                  <thead>
                    <tr><th>凭证号</th><th>类型</th><th>票面金额</th><th>银行核验金额</th><th>核验状态</th><th>冲正原凭证</th><th>核对时间</th><th>核对操作</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="v in currentCase.vouchers" :key="v.凭证号" :data-testid="`voucher-row-${v.凭证号}`">
                      <td><strong class="mono">{{ v.凭证号 }}</strong></td>
                      <td>{{ v.凭证类型 }}</td>
                      <td>{{ v.金额 === null ? '—（尚无可核金额）' : formatYuan(v.金额) }}</td>
                      <td>{{ v.核验金额 === null ? '待银行确认' : formatYuan(v.核验金额) }}</td>
                      <td><span class="badge" :class="badgeClass(v.核验状态)" :data-testid="`voucher-status-${v.凭证号}`">{{ v.核验状态 }}</span></td>
                      <td class="mono">{{ v.冲正原凭证 || '—' }}</td>
                      <td class="mono small">{{ v.核对时间 || '—' }}</td>
                      <td class="voucher-actions">
                        <input v-model="verifyAmounts[v.凭证号]" class="inline-input amount-input"
                          :placeholder="v.凭证类型 === '冲正凭证' ? '核验金额(元)，如 150000' : '核验金额(元)'"
                          :data-testid="`verify-amount-${v.凭证号}`" />
                        <label class="check-line small">
                          <input type="checkbox" v-model="timeoutFlags[v.凭证号]" :data-testid="`timeout-${v.凭证号}`" />
                          模拟超时
                        </label>
                        <button class="btn small-btn" type="button" :data-testid="`verify-${v.凭证号}`"
                          :disabled="busy === `verify-${v.凭证号}`" @click="verifyOne(v)">
                          银行核对
                        </button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <form class="voucher-form" data-testid="register-voucher-form" @submit.prevent="submitVoucher">
                <h5>补登记银行凭证（如另一席补报的冲正凭证）</h5>
                <div class="voucher-form-grid">
                  <label><span>凭证号</span>
                    <input v-model="voucherForm.凭证号" data-testid="voucher-no" placeholder="BK-216" required />
                  </label>
                  <label><span>凭证类型</span>
                    <select v-model="voucherForm.凭证类型" data-testid="voucher-type">
                      <option value="冲正凭证">冲正凭证</option>
                      <option value="到账回执">到账回执</option>
                    </select>
                  </label>
                  <label><span>金额（可留空＝尚无可核金额）</span>
                    <input v-model="voucherForm.金额" inputmode="decimal" data-testid="voucher-amount" placeholder="留空保持待核" />
                  </label>
                  <label><span>冲正原凭证</span>
                    <input v-model="voucherForm.冲正原凭证" data-testid="voucher-original" placeholder="BK-208" />
                  </label>
                </div>
                <button class="btn primary" type="submit" data-testid="register-voucher" :disabled="busy === 'register-voucher'">
                  {{ busy === 'register-voucher' ? '登记中…' : '补登记银行凭证' }}
                </button>
              </form>
            </section>

            <!-- 事件时间线 -->
            <section class="card-panel">
              <h4>核验与结算事件链</h4>
              <ol class="event-timeline" data-testid="event-timeline">
                <li v-for="(ev, i) in currentCase.events" :key="i" :class="`level-${ev.级别 || 'info'}`" :data-testid="`event-${i}`">
                  <div class="event-time mono">{{ ev.时间 }}</div>
                  <div class="event-body">
                    <span class="event-kind">{{ ev.类型 }}<template v-if="ev.对象"> · {{ ev.对象 }}</template></span>
                    <span class="event-actor">{{ ev['操作席/人'] }}</span>
                    <p>{{ ev.说明 }}</p>
                  </div>
                </li>
                <li v-if="!currentCase.events.length" class="empty-state">暂无事件</li>
              </ol>
            </section>
          </div>

          <aside class="detail-side">
            <section class="card-panel">
              <h4>分类判定</h4>
              <dl class="classify-dl">
                <dt>案件状态</dt><dd><span class="badge" :class="badgeClass(classification?.案件状态 || currentCase.案件状态)">{{ classification?.案件状态 || currentCase.案件状态 }}</span></dd>
                <dt>银行已核到账</dt><dd>{{ formatYuan(classification?.已核到账金额) }}</dd>
                <dt>银行已核冲销</dt><dd class="reversal-text">{{ formatYuan(classification?.已核冲销金额) }}</dd>
                <dt>当前可用净额</dt><dd class="available-text strong">{{ formatYuan(classification?.当前可用净额) }}</dd>
                <dt>待核凭证</dt><dd>{{ classification?.待核凭证?.join('、') || '无' }}</dd>
                <dt>已核零元冲销</dt><dd>{{ classification?.已核零元冲销 ? '是（可辨认）' : '否' }}</dd>
              </dl>
              <p class="hint-text">
                没有银行确认的金额一律「待补材料」；已核冲销是银行确认的冲销事件。
                两种「零」不得混为一谈。
              </p>
            </section>

            <section class="card-panel">
              <h4>去重与计数</h4>
              <p class="hint-text" data-testid="case-double-count">
                本案件结算凭据 {{ currentCase.settlement ? 1 : 0 }} 条；
                到账回执 {{ currentCase.vouchers.filter((v) => v.凭证类型 === '到账回执').length }} 张；
                同一凭证的重复确认由服务端幂等拦截，冲正凭证不产生结算。
              </p>
              <RouterLink class="btn" :to="`/receipt?engineering=${encodeURIComponent(currentCase.关联工程)}`">查看工程恢复视图</RouterLink>
            </section>

            <section class="card-panel drill-card">
              <h4>规定演练路径</h4>
              <ol class="drill-steps">
                <li>银行真实核对 BK-208（已预置 15 万回包）。</li>
                <li>在上方「进入工程确认」，可勾选模拟回包丢失。</li>
                <li>补登记 / 核对 BK-216 冲正凭证（先留金额＝待核，再填 150000 核验）。</li>
                <li>用 RC 凭据「恢复原确认」，核对当时已结算与去重结果。</li>
              </ol>
              <RouterLink class="link" to="/receipt">返回到账核验总览</RouterLink>
            </section>
          </aside>
        </div>
      </template>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import BucketPanel from '@/components/BucketPanel.vue'
import {
  formatWanFromYuan,
  formatYuan,
  receiptApi,
} from '@/api/receipt'
import type { BucketItem, ReceiptBucket, ReceiptCase, ReceiptResult, Voucher } from '@/api/receipt'

const route = useRoute()

const loading = ref(true)
const loadError = ref('')
const mode = ref<'overview' | 'case' | 'engineering'>('overview')
const overview = ref<Awaited<ReturnType<typeof receiptApi.overview>> | null>(null)
const detail = ref<Awaited<ReturnType<typeof receiptApi.caseDetail>> | null>(null)
const eng = ref<Awaited<ReturnType<typeof receiptApi.engineeringReceipts>> | null>(null)
const notice = ref<{ ok: boolean; text: string; code?: string } | null>(null)
const busy = ref('')
const confirmRequestId = ref('')
const simulateLoss = ref(false)
const verifyAmounts = ref<Record<string, string>>({})
const timeoutFlags = ref<Record<string, boolean>>({})
const voucherForm = ref({ 凭证号: '', 凭证类型: '冲正凭证', 金额: '', 冲正原凭证: 'BK-208' })

const engineeringRef = computed(() => String(route.query.engineering || 'engineering_treat-4'))
const engEngineeringName = computed(() => {
  const e = eng.value?.engineering as { 工程类型?: string; 项目编号?: string } | null
  return e?.['工程类型'] || e?.['项目编号'] || '工程治理'
})
const engContractor = computed(() => {
  const e = eng.value?.engineering as { 承建单位?: string } | null
  return e?.['承建单位'] || '—'
})

const currentCase = computed<ReceiptCase | null>(() => detail.value?.case ?? null)
const settlement = computed(() => currentCase.value?.settlement ?? null)
const classification = computed(() => detail.value?.classification ?? null)
const trace = computed(() => detail.value?.trace ?? null)
const primaryCredit = computed<Voucher | null>(() => {
  const credits = (currentCase.value?.vouchers || []).filter((v) => v.凭证类型 === '到账回执')
  return credits.find((v) => v.核验状态 === '已核') || credits[0] || null
})
const netClass = computed(() => {
  const net = classification.value?.当前可用净额 ?? 0
  if ((classification.value?.全额冲销 || (classification.value?.已核冲销金额 ?? 0) > 0) && net === 0) return 'reversal-text'
  return 'available-text'
})

const bucketData = computed<Record<ReceiptBucket, BucketItem[]>>(() => {
  if (mode.value === 'case' && detail.value) return detail.value.buckets
  if (mode.value === 'engineering' && eng.value) return eng.value.buckets
  return overview.value?.buckets ?? { available: [], verified_reversal: [], pending_material: [] }
})

const ovSummary = computed(() => {
  const s = overview.value?.summary
  return {
    cases: Number(s?.['案件数'] ?? 0),
    available: Number(s?.['可用款金额'] ?? 0),
    reversed: Number(s?.['已核冲销金额'] ?? 0),
    pending: Number(s?.['待补材料凭证数'] ?? 0),
  }
})

function bucketLabel(bucket: ReceiptBucket): string {
  return { available: '可用款', verified_reversal: '已核冲销', pending_material: '待补材料' }[bucket]
}

function badgeClass(text: string | undefined | null): string {
  const value = String(text || '')
  if (['已核', '已核到账', '可用款', '已结算'].includes(value)) return 'badge-已核'
  if (['待核', '待补材料', '核对超时'].includes(value) || value.startsWith('待核')) return 'badge-待核'
  if (['已核冲销', '部分冲销', '核对冲突'].includes(value) || value.includes('冲销')) return 'badge-已核冲销'
  if (value.includes('丢失')) return 'badge-回包丢失'
  if (value === '无') return 'badge'
  return 'badge'
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const paymentNo = route.params.paymentNo as string | undefined
    const voucherNo = route.params.voucherNo as string | undefined
    const engineering = route.query.engineering as string | undefined
    if (voucherNo) {
      mode.value = 'case'
      detail.value = await receiptApi.byVoucher(voucherNo)
    } else if (paymentNo) {
      mode.value = 'case'
      detail.value = await receiptApi.caseDetail(paymentNo)
    } else if (engineering) {
      mode.value = 'engineering'
      eng.value = await receiptApi.engineeringReceipts(engineering)
    } else {
      mode.value = 'overview'
      overview.value = await receiptApi.overview()
    }
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '到账数据读取失败'
  } finally {
    loading.value = false
  }
}

async function act(key: string, fn: () => Promise<ReceiptResult>): Promise<ReceiptResult | undefined> {
  busy.value = key
  try {
    const result = await fn()
    notice.value = { ok: Boolean(result.ok), text: result.message || (result.ok ? '操作完成' : '操作被拦截'), code: result.code }
    await load()
    return result
  } catch (error) {
    notice.value = { ok: false, text: error instanceof Error ? error.message : '操作失败' }
    return undefined
  } finally {
    busy.value = ''
  }
}

function verifyOne(v: Voucher) {
  const body: Record<string, unknown> = { actor: '到账详情页·银行核对' }
  const amount = verifyAmounts.value[v.凭证号]
  if (amount !== undefined && amount !== '') body.核验金额 = amount
  if (timeoutFlags.value[v.凭证号]) body.simulate_timeout = true
  void act(`verify-${v.凭证号}`, () => receiptApi.verifyVoucher(v.凭证号, body))
}

async function submitVoucher() {
  const no = voucherForm.value.凭证号.trim()
  if (!no || !currentCase.value) return
  const result = await act('register-voucher', () => receiptApi.registerVoucher({
    凭证号: no,
    凭证类型: voucherForm.value.凭证类型,
    付款单号: currentCase.value?.付款单号,
    金额: voucherForm.value.金额 === '' ? null : voucherForm.value.金额,
    冲正原凭证: voucherForm.value.冲正原凭证 || null,
    登记席位: '工程治理到账详情页',
  }))
  if (result?.ok && result.code === 'VOUCHER_REGISTERED') {
    voucherForm.value.凭证号 = ''
    voucherForm.value.金额 = ''
  }
}

function confirmEngineering() {
  if (!currentCase.value || !primaryCredit.value) return
  const body: Record<string, unknown> = {
    银行凭证号: primaryCredit.value.凭证号,
    项目编号: currentCase.value.项目编号,
    关联工程: currentCase.value.关联工程,
    operator: '工程治理席',
  }
  if (confirmRequestId.value.trim()) body.request_id = confirmRequestId.value.trim()
  if (simulateLoss.value) body.simulate_response_loss = true
  void act('confirm', () => receiptApi.confirmSettlement(body))
}

function repeatConfirm() {
  if (!currentCase.value?.settlement) return
  const vno = currentCase.value.settlement.银行凭证号
  void act('confirm', () => receiptApi.confirmSettlement({
    银行凭证号: vno,
    项目编号: currentCase.value?.项目编号,
    关联工程: currentCase.value?.关联工程,
    request_id: `EREQ-REPEAT-${Date.now()}`,
  }))
}

function recoverSettlement() {
  const s = settlement.value
  if (!s) return
  void act('recover', () => receiptApi.recoverSettlement({
    恢复凭据号: s.恢复凭据号,
    结算凭据号: s.结算凭据号,
    银行凭证号: s.银行凭证号,
  }))
}

function resetScenario() {
  void act('reset', () => receiptApi.reset('seed'))
}

function resetDrill() {
  void act('reset-drill', () => receiptApi.reset('drill'))
}

onMounted(load)
</script>

<style scoped>
.receipt-page { --rev: #b42318; --ok-green: #067647; --pending: #b54708; }
.card-panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin-bottom: 14px; }
.card-panel h4 { margin: 0 0 10px; font-size: 15px; }
.card-panel h5 { margin: 12px 0 8px; font-size: 13px; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
.small { font-size: 11px; color: var(--muted); }
.strong { font-weight: 700; }
.available-text { color: var(--ok-green); }
.reversal-text { color: var(--rev); }
.pending-text { color: var(--pending); }
.receipt-notice { border-radius: 8px; padding: 10px 14px; margin-bottom: 12px; font-size: 13px; border: 1px solid; }
.receipt-notice.ok { background: #ecfdf3; border-color: #86efac; color: #14532d; }
.receipt-notice.bad { background: #fef3f2; border-color: #fda29b; color: #7a271a; }
.legend-note, .hint-text { font-size: 12px; color: var(--muted); line-height: 1.7; margin: 6px 0 12px; }
.code-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; }
.code-chip { background: #eef2ff; border: 1px solid #c7d2fe; color: #3730a3; border-radius: 999px; padding: 3px 12px; font-size: 12px; font-weight: 600; }
.case-head { display: grid; grid-template-columns: 1fr 320px; gap: 18px; }
.case-head h3 { margin: 6px 0; font-size: 17px; }
.amount-line { font-size: 13px; margin: 8px 0 4px; }
.remark-line { font-size: 12px; color: var(--muted); margin: 4px 0 0; }
.trace-chain { background: #f8fafc; border: 1px dashed var(--border); border-radius: 8px; padding: 10px 12px; }
.trace-title { font-size: 12px; font-weight: 700; color: #334155; }
.trace-chain ol { margin: 8px 0 0; padding-left: 18px; }
.trace-chain li { font-size: 12px; line-height: 1.9; color: #475569; word-break: break-all; }
.detail-grid { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 14px; align-items: start; }
.detail-side { position: sticky; top: 12px; }
.badge { display: inline-block; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 600; white-space: nowrap; background: #f1f5f9; color: #334155; border: 1px solid #e2e8f0; }
.badge-已核, .badge-已核到账, .badge-可用款, .bucket-available { background: #ecfdf3; color: #067647; border-color: #abefc6; }
.badge-待核, .badge-待补材料, .badge-核对超时, .bucket-pending { background: #fffaeb; color: #b54708; border-color: #fedf89; }
.badge-冲正待核 { background: #fffaeb; color: #b54708; border-color: #fedf89; }
.badge-已核冲销, .badge-部分冲销, .badge-核对冲突, .bucket-verified_reversal { background: #fef3f2; color: #b42318; border-color: #fecdca; }
.badge-回包丢失 { background: #fff1f2; color: #be123c; border-color: #fecdd3; }
.bucket-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 14px; }
.bucket-card { background: #fff; border: 1px solid var(--border); border-top-width: 4px; border-radius: 10px; padding: 12px; }
.bucket-card.available { border-top-color: #16a34a; }
.bucket-card.reversed { border-top-color: #dc2626; }
.bucket-card.pending { border-top-color: #d97706; }
.bucket-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.bucket-head h5 { margin: 0; font-size: 13px; }
.bucket-count { background: #f1f5f9; border-radius: 999px; padding: 1px 10px; font-size: 12px; font-weight: 700; }
.bucket-hint { font-size: 11px; color: var(--muted); line-height: 1.6; margin: 6px 0 8px; }
.bucket-items { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; max-height: 360px; overflow: auto; }
.bucket-item { border: 1px solid #eef2f7; border-radius: 8px; padding: 8px; background: #fbfcfe; }
.bucket-item-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.bucket-type { font-size: 11px; background: #eef2ff; color: #4338ca; border-radius: 4px; padding: 0 6px; }
.bucket-amount { margin-left: auto; font-size: 12px; font-weight: 700; }
.bucket-item-sub { font-size: 11px; color: var(--muted); margin-top: 2px; }
.bucket-cred { font-size: 11px; color: #475569; margin-top: 2px; word-break: break-all; }
.bucket-reason { font-size: 11px; line-height: 1.6; color: #64748b; margin: 4px 0 0; }
.credential-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 16px; margin-bottom: 12px; }
.credential-grid > div { display: flex; flex-direction: column; gap: 2px; }
.credential-grid span { font-size: 11px; color: var(--muted); }
.rc-token { color: #7c3aed; }
.action-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.inline-input { border: 1px solid var(--border); border-radius: 6px; padding: 7px 10px; font-size: 13px; min-width: 220px; flex: 1; }
.amount-input { min-width: 150px; padding: 5px 8px; font-size: 12px; }
.check-line { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: #475569; white-space: nowrap; }
.small-btn { padding: 4px 10px; font-size: 12px; }
.voucher-actions { display: flex; flex-direction: column; gap: 4px; min-width: 230px; }
.voucher-form { margin-top: 14px; border-top: 1px dashed var(--border); padding-top: 10px; }
.voucher-form-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; }
.voucher-form-grid label span { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.voucher-form-grid input, .voucher-form-grid select { width: 100%; box-sizing: border-box; border: 1px solid var(--border); border-radius: 6px; padding: 7px 8px; font-size: 13px; }
.event-timeline { list-style: none; margin: 0; padding: 0; }
.event-timeline li { display: flex; gap: 12px; padding: 8px 0; border-bottom: 1px solid #f1f5f9; }
.event-time { width: 150px; flex-shrink: 0; color: var(--muted); padding-top: 2px; }
.event-body { font-size: 13px; }
.event-kind { font-weight: 700; margin-right: 8px; }
.event-actor { font-size: 12px; color: #64748b; }
.event-body p { margin: 3px 0 0; line-height: 1.7; color: #334155; }
.event-timeline li.level-warn .event-kind { color: #b54708; }
.event-timeline li.level-error .event-kind { color: #b42318; }
.classify-dl { display: grid; grid-template-columns: 96px 1fr; gap: 8px 10px; margin: 0; font-size: 13px; align-items: center; }
.classify-dl dt { color: var(--muted); font-size: 12px; }
.classify-dl dd { margin: 0; }
.drill-card { background: #fffbeb; border-color: #fde68a; }
.drill-steps { margin: 0 0 10px; padding-left: 18px; font-size: 12px; line-height: 2; color: #78350f; }
@media (max-width: 1100px) {
  .case-head, .detail-grid { grid-template-columns: 1fr; }
  .detail-side { position: static; }
  .bucket-grid { grid-template-columns: 1fr; }
  .voucher-form-grid { grid-template-columns: repeat(2, 1fr); }
}
</style>
