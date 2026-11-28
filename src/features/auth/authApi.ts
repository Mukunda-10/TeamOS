export type AuthUser = {
  id: string
  full_name: string
  email: string
  status: string
  created_at: string
  updated_at: string
}

type AccessTokenResponse = {
  access_token: string
  token_type: 'bearer'
  expires_in: number
}

type LoginResponse = AccessTokenResponse & { user: AuthUser }

type JsonRequest = {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: unknown
  accessToken?: string
  csrfToken?: string
}

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL?.trim()
  || `${window.location.protocol}//${window.location.hostname}:8000`).replace(/\/+$/, '')
const csrfCookieName = import.meta.env.VITE_CSRF_COOKIE_NAME?.trim() || 'teamos_csrf'
const csrfHeaderName = import.meta.env.VITE_CSRF_HEADER_NAME?.trim() || 'X-CSRF-Token'
const authPath = '/api/v1/auth'
const csrfBridgePath = '/api/v1/auth/csrf-bridge.html'

export class AuthApiError extends Error {
  constructor(message: string, readonly status: number, readonly retryAfter?: string) {
    super(message)
    this.name = 'AuthApiError'
  }
}

function cookieValue(cookieHeader: string, name: string): string | null {
  const prefix = `${encodeURIComponent(name)}=`
  const entry = cookieHeader.split(';').map((part) => part.trim()).find((part) => part.startsWith(prefix))
  if (!entry) return null
  try {
    return decodeURIComponent(entry.slice(prefix.length)) || null
  } catch {
    return null
  }
}

function readVisibleCsrfCookie(): string | null {
  return cookieValue(document.cookie, csrfCookieName)
}

/**
 * The backend scopes the readable CSRF cookie to /api/v1/auth. The SPA lives at
 * /, so it reads the same cookie from a same-origin static bridge under that
 * path. Refresh and logout still send the token only in the required header.
 */
async function getCsrfToken(): Promise<string | null> {
  const direct = readVisibleCsrfCookie()
  if (direct) return direct

  return new Promise((resolve) => {
    const frame = document.createElement('iframe')
    frame.title = 'CSRF cookie reader'
    frame.setAttribute('aria-hidden', 'true')
    frame.tabIndex = -1
    frame.style.cssText = 'position:fixed;width:1px;height:1px;left:-10px;top:-10px;opacity:0;pointer-events:none;border:0'

    let settled = false
    const finish = (token: string | null) => {
      if (settled) return
      settled = true
      window.clearTimeout(timeout)
      window.removeEventListener('message', onMessage)
      frame.remove()
      resolve(token)
    }
    const onMessage = (event: MessageEvent<unknown>) => {
      if (event.origin !== window.location.origin || event.source !== frame.contentWindow) return
      if (!event.data || typeof event.data !== 'object' || !('type' in event.data)
          || event.data.type !== 'teamos:csrf-cookie' || !('cookie' in event.data)
          || typeof event.data.cookie !== 'string') return
      finish(cookieValue(event.data.cookie, csrfCookieName))
    }
    const timeout = window.setTimeout(() => finish(null), 3000)
    window.addEventListener('message', onMessage)
    frame.src = new URL(csrfBridgePath, window.location.origin).toString()
    document.body.append(frame)
  })
}

async function requestJson<T>(path: string, request: JsonRequest = {}): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' })
  if (request.body !== undefined) headers.set('Content-Type', 'application/json')
  if (request.accessToken) headers.set('Authorization', `Bearer ${request.accessToken}`)
  if (request.csrfToken) headers.set(csrfHeaderName, request.csrfToken)

  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      method: request.method ?? 'GET',
      credentials: 'include',
      headers,
      body: request.body === undefined ? undefined : JSON.stringify(request.body),
    })
  } catch {
    throw new AuthApiError('TeamOS could not reach the API. Check the server and connection.', 0)
  }

  if (!response.ok) {
    let message = `Request failed (${response.status}).`
    try {
      const payload = await response.json() as { detail?: unknown }
      if (typeof payload.detail === 'string') message = payload.detail
      else if (Array.isArray(payload.detail)) {
        const messages = payload.detail.flatMap((item) =>
          item && typeof item === 'object' && 'msg' in item && typeof item.msg === 'string' ? [item.msg] : [])
        if (messages.length) message = messages.join(' ')
      }
    } catch {
      // Keep the safe status message when a proxy returned a non-JSON error.
    }
    throw new AuthApiError(message, response.status, response.headers.get('Retry-After') ?? undefined)
  }

  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

async function requestFormData<T>(path: string, accessToken: string, formData: FormData): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, { method: 'POST', credentials: 'include',
      headers: { Accept: 'application/json', Authorization: `Bearer ${accessToken}` }, body: formData })
  } catch {
    throw new AuthApiError('TeamOS could not reach the API. Check the server and connection.', 0)
  }
  if (!response.ok) {
    let message = `Request failed (${response.status}).`
    try {
      const payload = await response.json() as { detail?: unknown }
      if (typeof payload.detail === 'string') message = payload.detail
    } catch { /* retain the safe HTTP status */ }
    throw new AuthApiError(message, response.status, response.headers.get('Retry-After') ?? undefined)
  }
  return response.json() as Promise<T>
}

export async function registerAccount(input: { full_name: string; email: string; password: string }): Promise<AuthUser> {
  return requestJson<AuthUser>(`${authPath}/register`, { method: 'POST', body: input })
}

export async function loginAccount(input: { email: string; password: string }): Promise<LoginResponse> {
  return requestJson<LoginResponse>(`${authPath}/login`, { method: 'POST', body: input })
}

let refreshInFlight: Promise<AccessTokenResponse> | null = null

export function refreshAccessToken(): Promise<AccessTokenResponse> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      const csrfToken = await getCsrfToken()
      if (!csrfToken) throw new AuthApiError('Your session has expired. Please sign in again.', 401)
      return requestJson<AccessTokenResponse>(`${authPath}/refresh`, {
        method: 'POST',
        csrfToken,
      })
    })().finally(() => {
      refreshInFlight = null
    })
  }
  return refreshInFlight
}

export function fetchCurrentUser(accessToken: string): Promise<AuthUser> {
  return requestJson<AuthUser>(`${authPath}/me`, { accessToken })
}

export function authenticatedGet<T>(path: string, accessToken: string): Promise<T> {
  return requestJson<T>(path, { accessToken })
}

export function authenticatedPost<T>(path: string, accessToken: string, body: unknown): Promise<T> {
  return requestJson<T>(path, { method: 'POST', accessToken, body })
}

export function authenticatedRequest<T>(path: string, accessToken: string, method: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE', body?: unknown): Promise<T> {
  return requestJson<T>(path, { method, accessToken, body })
}

export function authenticatedUpload<T>(path: string, accessToken: string, formData: FormData): Promise<T> {
  return requestFormData<T>(path, accessToken, formData)
}

export async function authenticatedBlob(path: string, accessToken: string): Promise<Blob> {
  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, { credentials: 'include', headers: { Authorization: `Bearer ${accessToken}` } })
  } catch {
    throw new AuthApiError('TeamOS could not reach the API. Check the server and connection.', 0)
  }
  if (!response.ok) {
    let message = `Request failed (${response.status}).`
    try {
      const payload = await response.json() as { detail?: unknown }
      if (typeof payload.detail === 'string') message = payload.detail
    } catch { /* retain the safe HTTP status */ }
    throw new AuthApiError(message, response.status, response.headers.get('Retry-After') ?? undefined)
  }
  return response.blob()
}

export async function fetchCurrentUserWithRefresh(
  accessToken: string,
  accessTokenExpiresIn: number,
): Promise<{
  user: AuthUser
  accessToken: string
  expiresIn: number
}> {
  try {
    return { user: await fetchCurrentUser(accessToken), accessToken, expiresIn: accessTokenExpiresIn }
  } catch (error) {
    if (!(error instanceof AuthApiError) || error.status !== 401) throw error
    const refreshed = await refreshAccessToken()
    return {
      user: await fetchCurrentUser(refreshed.access_token),
      accessToken: refreshed.access_token,
      expiresIn: refreshed.expires_in,
    }
  }
}

export async function restoreAuthSession(): Promise<{ user: AuthUser; accessToken: string; expiresIn: number } | null> {
  try {
    const refreshed = await refreshAccessToken()
    const user = await fetchCurrentUser(refreshed.access_token)
    return { user, accessToken: refreshed.access_token, expiresIn: refreshed.expires_in }
  } catch (error) {
    if (error instanceof AuthApiError && (error.status === 401 || error.status === 403)) return null
    throw error
  }
}

export async function logoutSession(): Promise<void> {
  const csrfToken = await getCsrfToken()
  if (!csrfToken) throw new AuthApiError('Unable to verify logout. Reload the page and try again.', 403)
  await requestJson<{ status: 'ok' }>(`${authPath}/logout`, {
    method: 'POST',
    csrfToken,
  })
}
