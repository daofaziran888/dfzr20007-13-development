<template>
  <section class="page rectify-console">
    <header class="page-head">
      <div>
        <h2>督办详情 · 回访联系</h2>
        <p class="page-desc">
          督办人员凭回访授权单发起联系并提交结果；授权撤销后旧凭据不能再取号，
          已形成的回访结论仍可确认归档。
        </p>
      </div>
      <div class="identity-box">
        <span class="identity-label">当前督办人员</span>
        <strong>{{ currentUser ?? '未指定' }}</strong>
        <input v-model="userInput" data-testid="rect-operator-input" placeholder="输入工号，如 zhou.jiu" />
        <button class="btn" type="button" data-testid="rect-switch-user" @click="onSwitchUser">切换身份</button>
      </div>
    </header>

    <p v-if="message" class="page-foot"><span :class="messageClass">{{ message }}</span></p>

    <h3 class="section-title">督办单（仅展示由公众举报发起的督办）</h3>
    <table class="data-table" data-testid="rectify-table">
      <thead>
        <tr><th>督办单</th><th>污染问题</th><th>责任单位</th><th>整改期限</th><th>状态</th><th>回访办理</th></tr>
      </thead>
      <tbody>
        <tr v-for="order in rectifyOrders" :key="order.id" :data-testid="`rectify-${order.id}`">
          <td>#{{ order.id }}</td>
          <td>{{ order.污染问题 }}</td>
          <td>{{ order.责任单位 }}</td>
          <td>{{ order.整改期限 }}</td>
          <td>{{ order.status }}</td>
          <td class="row-actions">
            <button
              v-if="!authByRectify[order.id]"
              class="link" type="button"
              data-testid="rect-grant"
              @click="onGrantByRectify(order.id)"
            >凭督办发起回访授权</button>
            <template v-else>
              <button class="link" type="button" data-testid="rect-retrieve"
                      @click="onRetrieve(authByRectify[order.id].auth_no)">
                用授权单取号
              </button>
              <button class="link" type="button" data-testid="rect-call"
                      @click="onRecordCall(authByRectify[order.id].auth_no)">
                登记通话并提交结果
              </button>
            </template>
          </td>
        </tr>
        <tr v-if="!rectifyOrders.length">
          <td colspan="6" class="empty-state">暂无由公众举报发起的督办单</td>
        </tr>
      </tbody>
    </table>

    <div v-if="retrieved" class="retrieve-panel" data-testid="rect-retrieve-panel">
      <h3 class="section-title">取号留痕</h3>
      <p>授权单 {{ retrieved.auth_no }} ｜ 取号人 {{ retrieved.operator }} ｜ 时点 {{ retrieved.retrieved_at }}</p>
      <p class="full-contact" data-testid="rect-full-contact">完整举报人联系：{{ retrieved.full_contact }}</p>
    </div>

    <h3 class="section-title">本督办名下回访记录</h3>
    <table class="data-table" data-testid="rect-visit-table">
      <thead>
        <tr><th>回访编号</th><th>授权编号</th><th>状态</th><th>办理人</th><th>通话时点</th><th>结论</th><th>归档信息</th></tr>
      </thead>
      <tbody>
        <tr v-for="visit in rectifyVisits" :key="visit.id" :data-testid="`rect-visit-${visit.id}`">
          <td>{{ visit.id }}</td>
          <td>{{ visit.auth_no }}</td>
          <td>{{ visit.status }}</td>
          <td>{{ visit.handler }}</td>
          <td>{{ visit.called_at ?? '—' }}</td>
          <td>{{ visit.conclusion ?? '—' }}</td>
          <td>
            <template v-if="visit.archive">
              {{ visit.archive.archived_by }} 于 {{ visit.archive.archived_at }} 归档（原授权 {{ visit.archive.auth_no }}）
            </template>
            <template v-else>—</template>
          </td>
        </tr>
        <tr v-if="!rectifyVisits.length">
          <td colspan="7" class="empty-state">暂无回访记录</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { request } from '@/api/client'
import {
  fetchWhoami,
  grantByRectify,
  listAuthorizations,
  recordCall,
  retrieveContact,
  submitConclusion,
  switchUser,
  type Authorization,
  type Visit,
} from '@/api/contact-service'

type RectifyOrder = {
  id: number
  status: string
  污染问题: string
  责任单位: string
  整改期限: string
}

const currentUser = ref<string | null>(null)
const userInput = ref('')
const rectifyOrders = ref<RectifyOrder[]>([])
const authorizations = ref<Authorization[]>([])
const visits = ref<Visit[]>([])
const retrieved = ref<{ auth_no: string; operator: string; full_contact: string; retrieved_at: string } | null>(null)
const message = ref('')
const messageClass = ref('')

const authByRectify = computed<Record<number, Authorization>>(() => {
  const map: Record<number, Authorization> = {}
  for (const auth of authorizations.value) {
    if (auth.rectify_id != null) map[auth.rectify_id] = auth
  }
  return map
})

const rectifyAuthNos = computed(() => new Set(authorizations.value.map((auth) => auth.auth_no)))
const rectifyVisits = computed(() => visits.value.filter((visit) => rectifyAuthNos.value.has(visit.auth_no)))

function notify(text: string, ok = true) {
  message.value = text
  messageClass.value = ok ? '' : 'error-text'
}

async function refreshAll() {
  const who = await fetchWhoami()
  currentUser.value = who.current_user

  const authPayload = await listAuthorizations()
  authorizations.value = authPayload.items

  const visitResponse = await request('/api/contact/visits')
  const visitBody = await visitResponse.json()
  visits.value = visitBody.data.items as Visit[]

  const orderResponse = await request('/api/rectify_order?size=200')
  const orderBody = await orderResponse.json()
  // 由公众举报跨模块生成的督办单，污染问题统一带“公众举报:”前缀
  rectifyOrders.value = (orderBody.items as RectifyOrder[]).filter((order) =>
    String(order.污染问题 ?? '').startsWith('公众举报'),
  )
}

async function onSwitchUser() {
  try {
    const result = await switchUser(userInput.value.trim())
    currentUser.value = result.current_user
    notify(`已切换为 ${result.current_user ?? '未指定'}`)
  } catch (error) {
    notify(error instanceof Error ? error.message : '身份切换失败', false)
  }
}

function requireUser(): string {
  if (!currentUser.value) throw new Error('请先切换到具体督办人员身份')
  return currentUser.value
}

async function onGrantByRectify(rectifyId: number) {
  try {
    const auth = await grantByRectify(rectifyId, requireUser())
    notify(`已凭督办单 #${rectifyId} 生成回访授权单 ${auth.auth_no}`)
    await refreshAll()
  } catch (error) {
    notify(error instanceof Error ? error.message : '授权失败', false)
  }
}

async function onRetrieve(authNo: string) {
  try {
    retrieved.value = await retrieveContact(authNo, requireUser())
    notify('取号成功')
  } catch (error) {
    retrieved.value = null
    notify(error instanceof Error ? error.message : '取号被拒绝', false)
  }
}

async function onRecordCall(authNo: string) {
  try {
    const operator = requireUser()
    const visit = await recordCall(authNo, operator)
    const conclusion = window.prompt('请填写督办回访结果：')
    if (conclusion && conclusion.trim()) {
      await submitConclusion(visit.id, conclusion.trim(), operator)
    }
    notify('回访结果已提交，可在回访记录中确认归档')
    await refreshAll()
  } catch (error) {
    notify(error instanceof Error ? error.message : '回访登记失败', false)
  }
}

onMounted(refreshAll)
</script>

<style scoped>
.identity-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px 12px;
  font-size: 13px;
}
.identity-label { color: var(--muted); }
.identity-box input {
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 6px 8px;
  width: 180px;
}
.section-title { margin: 18px 0 8px; font-size: 15px; }
.retrieve-panel {
  margin-top: 16px;
  background: #fff;
  border: 1px solid var(--brand);
  border-radius: 8px;
  padding: 12px 16px;
}
.full-contact { font-size: 16px; font-weight: 600; }
</style>
