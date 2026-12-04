import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import RiskDashboard from '@/views/RiskDashboard.vue'
import ReceiptDetailView from '@/views/ReceiptDetailView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/risk', name: 'risk', component: RiskDashboard },
    // 资金登记工作台与工程治理到账详情共用的银行凭证/恢复凭据页
    { path: '/receipt/:paymentNo?', name: 'receipt', component: ReceiptDetailView },
    { path: '/voucher/:voucherNo', name: 'voucher', component: ReceiptDetailView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
