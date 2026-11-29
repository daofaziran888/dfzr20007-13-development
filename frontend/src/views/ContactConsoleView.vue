<template>
  <section class="page contact-console">
    <header class="page-head">
      <div>
        <h2>回访授权台</h2>
        <p class="page-desc">
          完整举报人联系只对当前生效授权单上的经办人开放；授权撤销后旧凭据不能再取号，
          已形成的在途结论仍由继任者归档，不要求重新拨打。
        </p>
      </div>
      <div class="identity-box">
        <span class="identity-label">当前经办人</span>
        <strong>{{ currentUser ?? '未指定' }}</strong>
        <input v-model="userInput" data-testid="operator-input" placeholder="输入工号，如 zhang.san" />
        <button class="btn" type="button" data-testid="switch-user" @click="onSwitchUser">切换身份</button>
      </div>
    </header>

    <p v-if="message" class="page-foot"><span :class="messageClass">{{ message }}</span></p>

    <!-- 待办：继任者能区分在途结论与尚未联系的下一笔 -->
    <h3 class="section-title">我的回访待办</h3>
    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">在途结论待归档</span>
        <strong class="stat-value">{{ todos.inflight.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">尚未联系</span>
        <strong class="stat-value">{{ todos.uncontacted.length }}</strong>
      </article>
    </div>

    <table class="data-table" data-testid="todo-table">
      <thead>
        <tr><th>回访编号</th><th>授权编号</th><th>举报记录</th><th>待办类型</th><th>通话时点</th><th>在途结论</th><th>办理</th></tr>
      </thead>
      <tbody>
        <tr v-for="visit in todoRows" :key="visit.id" :data-testid="`todo-${visit.id}`">
          <td>{{ visit.id }}</td>
          <td>{{ visit.auth_no }}</td>
          <td>#{{ visit.report_id }}</td>
          <td>{{ visit.todo_type }}</td>
          <td>{{ visit.called_at ?? '—' }}</td>
          <td>{{ visit.conclusion ?? '—' }}</td>
          <td class="row-actions">
            <button
              v-if="visit.todo_type === '在途结论待归档'"
              class="link" type="button"
              data-testid="archive-visit"
              @click="onArchive(visit.id)"
            >归档结论</button>
            <button
              v-else
              class="link" type="button"
              data-testid="record-call"
              @click="onRecordCall(visit.auth_no)"
            >登记通话</button>
          </td>
        </tr>
        <tr v-if="!todoRows.length">
          <td colspan="7" class="empty-state">当前经办人没有待办回访</td>
        </tr>
      </tbody>
    </table>

    <!-- 举报记录与授权：联系方式按授权受控披露 -->
    <h3 class="section-title">举报记录与回访授权</h3>
    <table class="data-table" data-testid="report-table">
      <thead>
        <tr>
          <th>举报</th><th>举报内容</th><th>受理日期</th><th>处理结论</th>
          <th>举报人联系</th><th>可见范围</th><th>生效授权</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="report in reports" :key="report.id" :data-testid="`report-${report.id}`">
          <td>#{{ report.id }}</td>
          <td>{{ report.举报内容 }}</td>
          <td>{{ report.受理日期 }}</td>
          <td>{{ report.处理结论 }}</td>
          <td :data-testid="`contact-${report.id}`">{{ report.举报人联系 }}</td>
          <td>{{ report.contact_access }}</td>
          <td>{{ report.active_auth_no ?? '—' }}</td>
          <td class="row-actions">
            <button class="link" type="button" data-testid="grant-auth" @click="onGrant(Number(report.id))">
              批准回访
            </button>
          </td>
        </tr>
      </tbody>
    </table>

    <!-- 授权单列表：取号、通话、交接、撤销、开启下一笔 -->
    <h3 class="section-title">回访授权单</h3>
    <table class="data-table" data-testid="auth-table">
      <thead>
        <tr>
          <th>授权编号</th><th>来源</th><th>举报</th><th>状态</th><th>当前经办人</th>
          <th>批准时点</th><th>撤销时点</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="auth in authorizations" :key="auth.auth_no" :data-testid="`auth-${auth.auth_no}`">
          <td>{{ auth.auth_no }}</td>
          <td>{{ auth.source }}<template v-if="auth.rectify_id">（督办#{{ auth.rectify_id }}）</template></td>
          <td>#{{ auth.report_id }}</td>
          <td :data-testid="`auth-status-${auth.auth_no}`">{{ auth.status }}</td>
          <td>{{ auth.current_handler }}</td>
          <td>{{ auth.granted_at }}</td>
          <td>{{ auth.revoked_at ?? '—' }}</td>
          <td class="row-actions auth-actions">
            <button class="link" type="button" data-testid="retrieve-contact" @click="onRetrieve(auth.auth_no)">
              凭单取号
            </button>
            <button class="link" type="button" data-testid="record-call-auth" @click="onRecordCall(auth.auth_no)">
              登记通话
            </button>
            <button class="link" type="button" data-testid="open-next" @click="onOpenNext(auth.auth_no)">
              开启下一笔
            </button>
            <button class="link" type="button" data-testid="handover-auth" @click="onHandover(auth)">
              经办交接
            </button>
            <button class="link danger" type="button" data-testid="revoke-auth" @click="onRevoke(auth.auth_no)">
              撤销授权
            </button>
          </td>
        </tr>
        <tr v-if="!authorizations.length">
          <td colspan="8" class="empty-state">尚未生成回访授权单</td>
        </tr>
      </tbody>
    </table>

    <!-- 受控取号结果 -->
    <div v-if="retrieved" class="retrieve-panel" data-testid="retrieve-panel">
      <h3 class="section-title">取号留痕</h3>
      <p>授权单 {{ retrieved.auth_no }} ｜ 取号人 {{ retrieved.operator }} ｜ 时点 {{ retrieved.retrieved_at }}</p>
      <p class="full-contact" data-testid="full-contact">完整举报人联系：{{ retrieved.full_contact }}</p>
      <p class="page-desc">该号码仅本次展示，页面刷新后需重新凭有效授权单取号。</p>
    </div>

    <!-- 交接弹窗 -->
    <div v-if="handoverTarget" class="modal-backdrop" data-testid="handover-modal">
      <form class="modal" @submit.prevent="confirmHandover">
        <h3>经办交接 — {{ handoverTarget.auth_no }}</h3>
        <p class="page-desc">在途回访的实际办理人保留不变，待办转交给继任者。</p>
        <label class="create-field">
          <span>继任经办人工号</span>
          <input v-model="successorInput" data-testid="successor-input" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="handoverTarget = null">取消</button>
          <button class="btn primary" type="submit" data-testid="confirm-handover">确认交接</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  archiveVisit,
  fetchReports,
  fetchTodos,
  fetchWhoami,
  grantAuthorization,
  handover,
  listAuthorizations,
  openNextVisit,
  recordCall,
  retrieveContact,
  revoke,
  submitConclusion,
  switchUser,
  type Authorization,
  type ReportView,
  type Visit,
} from '@/api/contact-service'

type Todos = { inflight: Visit[]; uncontacted: Visit[]; total: number }

const currentUser = ref<string | null>(null)
const userInput = ref('')
const reports = ref<ReportView[]>([])
const authorizations = ref<Authorization[]>([])
const todos = ref<Todos>({ inflight: [], uncontacted: [], total: 0 })
const retrieved = ref<{ auth_no: string; operator: string; full_contact: string; retrieved_at: string } | null>(null)
const handoverTarget = ref<Authorization | null>(null)
const successorInput = ref('')
const message = ref('')
const messageClass = ref('')

const todoRows = computed<Visit[]>(() => [...todos.value.inflight, ...todos.value.uncontacted])

function notify(text: string, ok = true) {
  message.value = text
  messageClass.value = ok ? '' : 'error-text'
}

async function refreshAll() {
  const who = await fetchWhoami()
  currentUser.value = who.current_user
  const reportPayload = await fetchReports(who.current_user ?? undefined)
  reports.value = reportPayload.items
  const authPayload = await listAuthorizations()
  authorizations.value = authPayload.items
  if (who.current_user) {
    todos.value = await fetchTodos(who.current_user)
  } else {
    todos.value = { inflight: [], uncontacted: [], total: 0 }
  }
}

async function onSwitchUser() {
  try {
    const result = await switchUser(userInput.value.trim())
    currentUser.value = result.current_user
    await refreshAll()
    notify(`已切换为 ${result.current_user ?? '未指定'}`)
  } catch (error) {
    notify(error instanceof Error ? error.message : '身份切换失败', false)
  }
}

function requireUser(): string {
  if (!currentUser.value) throw new Error('请先切换到具体经办人身份')
  return currentUser.value
}

async function onGrant(reportId: number) {
  try {
    const auth = await grantAuthorization(reportId, requireUser())
    notify(`已生成回访授权单 ${auth.auth_no}，并附带一笔待联系回访`)
    await refreshAll()
  } catch (error) {
    notify(error instanceof Error ? error.message : '授权失败', false)
  }
}

async function onRetrieve(authNo: string) {
  try {
    retrieved.value = await retrieveContact(authNo, requireUser())
    notify('取号成功，完整号码仅对当前经办人展示')
  } catch (error) {
    retrieved.value = null
    notify(error instanceof Error ? error.message : '取号被拒绝', false)
  }
}

async function onRecordCall(authNo: string) {
  try {
    const operator = requireUser()
    const visit = await recordCall(authNo, operator)
    const conclusion = window.prompt('电话已拨通，请填写回访结论：')
    if (conclusion && conclusion.trim()) {
      await submitConclusion(visit.id, conclusion.trim(), operator)
      notify('通话与在途结论已登记，等待确认归档')
    } else {
      notify('已登记通话，结论稍后可在待办中补充')
    }
    await refreshAll()
  } catch (error) {
    notify(error instanceof Error ? error.message : '通话登记失败', false)
  }
}

async function onArchive(visitId: number) {
  try {
    await archiveVisit(visitId, requireUser())
    notify('回访结论已归档，办理人、时点与原授权编号已保留')
    await refreshAll()
  } catch (error) {
    notify(error instanceof Error ? error.message : '归档失败', false)
  }
}

async function onOpenNext(authNo: string) {
  try {
    await openNextVisit(authNo, requireUser())
    notify('已开启下一笔待联系回访')
    await refreshAll()
  } catch (error) {
    notify(error instanceof Error ? error.message : '开启回访失败', false)
  }
}

function onHandover(auth: Authorization) {
  handoverTarget.value = auth
  successorInput.value = ''
}

async function confirmHandover() {
  if (!handoverTarget.value) return
  try {
    await handover(handoverTarget.value.auth_no, successorInput.value.trim(), requireUser())
    notify(`授权单 ${handoverTarget.value.auth_no} 已交接给 ${successorInput.value.trim()}`)
    handoverTarget.value = null
    await refreshAll()
  } catch (error) {
    notify(error instanceof Error ? error.message : '交接失败', false)
  }
}

async function onRevoke(authNo: string) {
  try {
    await revoke(authNo, requireUser())
    notify('授权已撤销：新取号请求将被拒绝，未联系回访已退回，在途结论仍可归档')
    await refreshAll()
  } catch (error) {
    notify(error instanceof Error ? error.message : '撤销失败', false)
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
.auth-actions { flex-wrap: wrap; }
.link.danger { color: #b42318; }
.retrieve-panel {
  margin-top: 16px;
  background: #fff;
  border: 1px solid var(--brand);
  border-radius: 8px;
  padding: 12px 16px;
}
.full-contact { font-size: 16px; font-weight: 600; }
</style>
