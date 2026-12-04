/** 到账核验 / 银行凭证 / 工程实到恢复接口封装。 */
import { request } from './client'

export type ReceiptBucket = 'available' | 'verified_reversal' | 'pending_material'

export interface Voucher {
  凭证号: string
  凭证类型: '到账回执' | '冲正凭证' | string
  付款单号: string
  项目编号: string
  关联工程: string
  金额: number | null
  核验金额: number | null
  核验状态: string
  银行回包号?: string
  核对请求号?: string
  核对时间?: string | null
  核对次数?: number
  冲正原凭证?: string | null
  登记席位?: string
  登记时间?: string
  备注?: string
}

export interface Settlement {
  结算凭据号: string
  恢复凭据号: string
  项目编号: string
  付款单号: string
  银行凭证号: string
  关联工程: string
  隐患点编号?: string
  结算金额: number
  确认请求号: string
  确认人?: string
  确认时间: string
  状态: string
  回包状态: string
  恢复状态?: string
  恢复次数?: number
  重复确认次数?: number
  冲销状态?: string
  最后恢复时间?: string | null
}

export interface ReceiptEvent {
  时间: string
  类型: string
  对象?: string
  '操作席/人': string
  说明: string
  级别?: string
}

export interface ReceiptCase {
  id: number
  付款单号: string
  项目编号: string
  项目名称: string
  关联工程: string
  工程名称?: string
  隐患点编号: string
  期次: string
  期次序号?: number
  付款金额: number | null
  登记实到金额?: number | null
  经办人?: string
  登记席位?: string
  登记人?: string
  登记日期?: string
  fund_allocate_id?: number | null
  核验状态: string
  案件状态: string
  主到账凭证号?: string | null
  最新冲正凭证号?: string | null
  结算凭据号?: string | null
  恢复凭据号?: string | null
  备注说明?: string
  vouchers: Voucher[]
  settlement: Settlement | null
  events: ReceiptEvent[]
}

export interface Classification {
  案件状态: string
  主分类: ReceiptBucket
  已核到账金额: number
  已核冲销金额: number
  当前可用净额: number
  待核凭证数: number
  冲正待核: boolean
  有未核到账凭证: boolean
  已核零元冲销: boolean
  全额冲销: boolean
  部分冲销: boolean
  待核凭证: string[]
}

export interface BucketItem {
  bucket: ReceiptBucket
  bucket_label: string
  项目编号: string
  付款单号: string
  期次: string
  关联工程: string
  隐患点编号: string
  凭证号: string
  凭证类型: string
  票面金额: number | null
  核验金额: number | null
  金额是否已核: boolean
  核验状态: string
  冲正原凭证?: string | null
  银行回包号?: string
  核对时间?: string | null
  结算凭据号?: string | null
  恢复凭据号?: string | null
  结算金额?: number | null
  结算状态?: string | null
  结算确认时间?: string | null
  回包状态?: string | null
  关联原结算凭据号?: string | null
  reason: string
}

export interface ReceiptResult {
  ok: boolean
  code?: string
  message?: string
  [key: string]: unknown
}

async function post<T = ReceiptResult>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as T
}

async function get<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return (await response.json()) as T
}

export const receiptApi = {
  overview: (project = '', engineering = '') => {
    const query = new URLSearchParams()
    if (project) query.set('project', project)
    if (engineering) query.set('engineering', engineering)
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return get<{
      ok: boolean
      projects: Array<{
        项目编号: string
        项目名称: string
        关联工程: string
        期次: string
        付款单数: number
        付款金额合计: number
        付款单: Array<{ 付款单号: string; 期次: string; 付款金额: number; 案件状态: string; 主分类: ReceiptBucket }>
      }>
      buckets: Record<ReceiptBucket, BucketItem[]>
      summary: Record<string, unknown>
    }>(`/api/fund-receipt/overview${suffix}`)
  },

  caseDetail: (paymentNo: string) =>
    get<{
      ok: boolean
      code?: string
      message?: string
      case: ReceiptCase
      classification: Classification
      buckets: Record<ReceiptBucket, BucketItem[]>
      trace: { 工程治理: Record<string, unknown> | null; 隐患点: Record<string, unknown> | null; 资金台账原清单行: Record<string, unknown> | null; 归属链路: string[] }
      double_count: Record<string, unknown>
    }>(`/api/fund-receipt/cases/${encodeURIComponent(paymentNo)}`),

  byVoucher: (voucherNo: string) =>
    get<{
      ok: boolean
      code?: string
      message?: string
      case: ReceiptCase
      classification: Classification
      buckets: Record<ReceiptBucket, BucketItem[]>
      trace: { 工程治理: Record<string, unknown> | null; 隐患点: Record<string, unknown> | null; 资金台账原清单行: Record<string, unknown> | null; 归属链路: string[] }
      double_count: Record<string, unknown>
      focus_voucher?: Voucher
    }>(`/api/fund-receipt/by-voucher/${encodeURIComponent(voucherNo)}`),

  engineeringReceipts: (treatRef: string) =>
    get<{
      ok: boolean
      engineering: Record<string, unknown> | null
      cases: ReceiptCase[]
      buckets: Record<ReceiptBucket, BucketItem[]>
      summary: {
        付款单数: number
        结算凭据数: number
        去重到账凭证数: number
        历史已结算金额: number
        已核冲销金额: number
        当前可用净额: number
        待补材料凭证数: number
        重复计数检查: Record<string, unknown>
      }
    }>(`/api/fund-receipt/engineering/${encodeURIComponent(treatRef)}/receipts`),

  settlements: (project = '') =>
    get<{ ok: boolean; items: Settlement[]; total: number; double_count: Record<string, unknown> }>(
      `/api/fund-receipt/settlements${project ? `?project=${encodeURIComponent(project)}` : ''}`,
    ),

  registerPayment: (values: Record<string, unknown>) => post('/api/fund-receipt/cases', values),
  registerVoucher: (values: Record<string, unknown>) => post('/api/fund-receipt/vouchers', values),
  verifyVoucher: (voucherNo: string, values: Record<string, unknown>) =>
    post(`/api/fund-receipt/vouchers/${encodeURIComponent(voucherNo)}/verify`, values),
  confirmSettlement: (values: Record<string, unknown>) =>
    post('/api/fund-receipt/settlements/confirm', values),
  recoverSettlement: (values: Record<string, unknown>) =>
    post('/api/fund-receipt/settlements/recover', values),
  reset: (mode: 'seed' | 'drill' = 'seed') => post('/api/fund-receipt/reset', { mode }),
}

export function formatYuan(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—'
  const n = Number(value)
  return `${n.toLocaleString('zh-CN', { maximumFractionDigits: 2 })} 元`
}

export function formatWanFromYuan(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return `${(Number(value) / 10000).toLocaleString('zh-CN', { maximumFractionDigits: 2 })} 万元`
}
