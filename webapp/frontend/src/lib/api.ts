import i18n, { translateMessage, type ServerMessage } from '@/lib/i18n'

// FastAPI sends `detail` as a string for HTTPException and as a list of
// {msg, ...} objects for validation errors (422).
// Ring Off's own errors also carry `code` and `params`, so they can be shown in
// the user's language; `detail` stays the English text.
function errorMessage(data: (Partial<ServerMessage> & { detail?: unknown }) | null, status: number): string {
  const detail = data?.detail
  if (typeof detail === 'string' && detail) {
    return translateMessage(data?.code ? { code: data.code, params: data.params } : null, detail)
  }
  if (Array.isArray(detail)) {
    const msgs = detail
      .map(d => (d && typeof d === 'object' && 'msg' in d ? String(d.msg) : ''))
      .filter(Boolean)
    if (msgs.length) return msgs.join('; ')
  }
  return `HTTP ${status}`
}

// Fired when the server says the session is gone (expired, logged out
// elsewhere, password changed). App re-checks /api/app/status and shows the
// login screen instead of an empty dashboard.
export const AUTH_CHANGED_EVENT = 'ringoff:auth-changed'

export function notifyAuthChanged() {
  window.dispatchEvent(new Event(AUTH_CHANGED_EVENT))
}

async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  }).catch(() => { throw new Error(i18n.t('errors.network')) })
  // A proxy or a crash can answer with plain text ("Internal Server Error");
  // parsing that as JSON used to surface "Unexpected token 'I'…" in the UI.
  let data: any = null
  if ((res.headers.get('content-type') ?? '').includes('application/json')) {
    data = await res.json().catch(() => null)
  }
  // 401 from the login endpoint itself just means a wrong password.
  if (res.status === 401 && path !== '/api/app/login') notifyAuthChanged()
  if (!res.ok) throw new Error(errorMessage(data, res.status))
  return data as T
}

export const api = {
  get:    <T>(path: string)                  => request<T>(path),
  post:   <T>(path: string, body: unknown)   => request<T>(path, 'POST', body),
  delete: <T>(path: string)                  => request<T>(path, 'DELETE'),
}
