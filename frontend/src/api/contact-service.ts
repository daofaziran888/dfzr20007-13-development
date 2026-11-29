import { request } from './client'

/** 举报人联系授权与回访交接 API。经办人身份通过 X-Operator 请求头传递。 */

export type Authorization = {
  id: number
  auth_no: string
  report_id: number
  rectify_id: number | null
  source: string
  granted_by: string
  granted_at: string
  revoked: boolean
  revoked_at: string | null
  revoked_by: string | null
  status: string
  current_handler: string
  history: { at: string; type: string; from: string | null; to: string | null; operator: string }[]
}

export type Visit = {
  id: number
  auth_no: string
  report_id: number
  rectify_id: number | null
  handler: string
  called_at: string | null
  call_note: string | null
  conclusion: string | null
  submitted_at: string | null
  status: string
  confirmed_by: string | null
  confirmed_at: string | null
  archive: Record<string, string> | null
  closed_at: string | null
  close_reason: string | null
  todo_type?: string
  auth_status?: string
}

export type ReportView = {
  id: number
  举报内容: string
  举报人联系: string
  受理日期: string
  处理结论: string
  contact_access: string
  active_auth_no: string | null
  [field: string]: string | number | boolean | null
}

type Envelope<T> = { ok: boolean; data: T }

async function call<T>(path: string, init?: RequestInit, operator?: string): Promise<T> {
  const response = await request(path, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(operator ? { 'X-Operator': operator } : {}),
      ...(init?.headers ?? {}),
    },
  })
  if (!response.ok) {
    let message = `接口返回 ${response.status}`
    try {
      const body = await response.json()
      if (body?.detail) message = body.detail
    } catch {
      // 非 JSON 错误响应时保留默认提示
    }
    throw new Error(message)
  }
  const body = (await response.json()) as Envelope<T>
  return body.data
}

export function switchUser(user: string) {
  return call<{ current_user: string | null }>('/api/contact/switch-user', {
    method: 'POST',
    body: JSON.stringify({ user }),
  })
}

export function fetchWhoami() {
  return call<{ current_user: string | null }>('/api/contact/whoami')
}

export function grantAuthorization(reportId: number, operator: string) {
  return call<Authorization>('/api/contact/authorizations/grant', {
    method: 'POST',
    body: JSON.stringify({ report_id: reportId }),
  }, operator)
}

export function grantByRectify(rectifyId: number, operator: string) {
  return call<Authorization>('/api/contact/authorizations/grant-by-rectify', {
    method: 'POST',
    body: JSON.stringify({ rectify_id: rectifyId }),
  }, operator)
}

export function handover(authNo: string, successor: string, operator: string) {
  return call<Authorization>('/api/contact/authorizations/handover', {
    method: 'POST',
    body: JSON.stringify({ auth_no: authNo, successor }),
  }, operator)
}

export function revoke(authNo: string, operator: string) {
  return call<Authorization>('/api/contact/authorizations/revoke', {
    method: 'POST',
    body: JSON.stringify({ auth_no: authNo }),
  }, operator)
}

export function listAuthorizations() {
  return call<{ items: Authorization[] }>('/api/contact/authorizations')
}

export function retrieveContact(authNo: string, operator: string) {
  return call<{ auth_no: string; report_id: number; operator: string; full_contact: string; retrieved_at: string }>(
    '/api/contact/retrieve',
    { method: 'POST', body: JSON.stringify({ auth_no: authNo }) },
    operator,
  )
}

export function recordCall(authNo: string, operator: string, note?: string) {
  return call<Visit>('/api/contact/visits/record-call', {
    method: 'POST',
    body: JSON.stringify({ auth_no: authNo, note: note ?? null }),
  }, operator)
}

export function submitConclusion(visitId: number, conclusion: string, operator: string) {
  return call<Visit>('/api/contact/visits/submit-conclusion', {
    method: 'POST',
    body: JSON.stringify({ visit_id: visitId, conclusion }),
  }, operator)
}

export function archiveVisit(visitId: number, operator: string) {
  return call<Visit>('/api/contact/visits/archive', {
    method: 'POST',
    body: JSON.stringify({ visit_id: visitId }),
  }, operator)
}

export function openNextVisit(authNo: string, operator: string) {
  return call<Visit>('/api/contact/visits/open-next', {
    method: 'POST',
    body: JSON.stringify({ auth_no: authNo }),
  }, operator)
}

export function fetchTodos(operator: string) {
  return call<{ operator: string; inflight: Visit[]; uncontacted: Visit[]; total: number }>(
    '/api/contact/todos',
    { headers: { 'X-Operator': operator } },
  )
}

export function fetchVisits(authNo?: string) {
  const query = authNo ? `?auth_no=${encodeURIComponent(authNo)}` : ''
  return call<{ items: Visit[] }>(`/api/contact/visits${query}`)
}

export function fetchReports(operator?: string) {
  return call<{ items: ReportView[] }>('/api/contact/reports', {
    headers: operator ? { 'X-Operator': operator } : {},
  })
}
