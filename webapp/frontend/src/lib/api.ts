// FastAPI sends `detail` as a string for HTTPException and as a list of
// {msg, ...} objects for validation errors (422).
function errorMessage(detail: unknown, status: number): string {
  if (typeof detail === 'string' && detail) return detail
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
  })
  // A proxy or a crash can answer with plain text ("Internal Server Error");
  // parsing that as JSON used to surface "Unexpected token 'I'…" in the UI.
  let data: any = null
  if ((res.headers.get('content-type') ?? '').includes('application/json')) {
    data = await res.json().catch(() => null)
  }
  // 401 from the login endpoint itself just means a wrong password.
  if (res.status === 401 && path !== '/api/app/login') notifyAuthChanged()
  if (!res.ok) throw new Error(errorMessage(data?.detail, res.status))
  return data as T
}

export const api = {
  get:    <T>(path: string)                  => request<T>(path),
  post:   <T>(path: string, body: unknown)   => request<T>(path, 'POST', body),
  delete: <T>(path: string)                  => request<T>(path, 'DELETE'),
}
