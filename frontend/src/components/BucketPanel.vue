<template>
  <div class="bucket-grid" data-testid="bucket-panel">
    <section
      v-for="group in groups"
      :key="group.key"
      class="bucket-card"
      :class="group.cls"
      :data-testid="group.testid"
    >
      <header class="bucket-head">
        <h5>{{ group.title }}</h5>
        <span class="bucket-count">{{ buckets[group.key]?.length || 0 }}</span>
      </header>
      <p class="bucket-hint">{{ group.hint }}</p>
      <ul class="bucket-items">
        <li
          v-for="item in buckets[group.key] || []"
          :key="`${item.凭证号}-${item.付款单号}`"
          class="bucket-item"
          :data-testid="`bucket-item-${item.凭证号}`"
        >
          <div class="bucket-item-line">
            <strong class="mono">{{ item.凭证号 }}</strong>
            <span class="bucket-type">{{ item.凭证类型 }}</span>
            <span class="bucket-amount">
              {{ item.核验金额 !== null ? formatYuan(item.核验金额) : '金额待核' }}
            </span>
          </div>
          <div class="bucket-item-sub">{{ item.项目编号 }} · {{ item.付款单号 }} · {{ item.期次 || '' }}</div>
          <div v-if="item.结算凭据号" class="bucket-cred mono">
            结算 {{ item.结算凭据号 }}<template v-if="item.恢复凭据号"> / RC {{ item.恢复凭据号 }}</template>
          </div>
          <p class="bucket-reason">{{ item.reason }}</p>
        </li>
      </ul>
    </section>
  </div>
</template>

<script setup lang="ts">
import { formatYuan } from '@/api/receipt'
import type { BucketItem, ReceiptBucket } from '@/api/receipt'

defineProps<{ buckets: Record<ReceiptBucket, BucketItem[]> }>()

const groups: Array<{ key: ReceiptBucket; title: string; testid: string; cls: string; hint: string }> = [
  { key: 'available', title: '可用款（银行已核到账）', testid: 'bucket-available', cls: 'available', hint: '已有银行凭证确认到账，恢复凭据有效，计入实际工程结算' },
  { key: 'verified_reversal', title: '已核冲销（银行已确认冲正）', testid: 'bucket-reversed', cls: 'reversed', hint: '冲正已经银行核验，净额归零或扣减；只冲减不新增结算' },
  { key: 'pending_material', title: '待补材料（金额未确认/超时）', testid: 'bucket-pending', cls: 'pending', hint: '尚无银行确认金额，保持待核，绝不能按零到账处理' },
]
</script>

<style scoped>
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
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
.bucket-type { font-size: 11px; background: #eef2ff; color: #4338ca; border-radius: 4px; padding: 0 6px; }
.bucket-amount { margin-left: auto; font-size: 12px; font-weight: 700; }
.bucket-item-sub { font-size: 11px; color: var(--muted); margin-top: 2px; }
.bucket-cred { font-size: 11px; color: #475569; margin-top: 2px; word-break: break-all; }
.bucket-reason { font-size: 11px; line-height: 1.6; color: #64748b; margin: 4px 0 0; }
@media (max-width: 1100px) {
  .bucket-grid { grid-template-columns: 1fr; }
}
</style>
