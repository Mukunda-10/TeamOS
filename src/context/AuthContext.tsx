import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import {
  AuthApiError,
  authenticatedRequest,
  authenticatedUpload,
  authenticatedBlob,
  fetchCurrentUser,
  fetchCurrentUserWithRefresh,
  loginAccount,
  logoutSession,
  registerAccount,
  refreshAccessToken,
  restoreAuthSession,
  type AuthUser,
} from '@/features/auth/authApi'

type AuthStatus = 'loading' | 'authenticated' | 'anonymous' | 'error'

type AuthContextValue = {
  status: AuthStatus
  user: AuthUser | null
  accessToken: string | null
  restoreError: string | null
  login: (input: { email: string; password: string }) => Promise<void>
  register: (input: { full_name: string; email: string; password: string }) => Promise<AuthUser>
  logout: () => Promise<void>
  retryRestore: () => Promise<void>
  getAuthenticatedJson: <T>(path: string) => Promise<T>
  postAuthenticatedJson: <T>(path: string, body: unknown) => Promise<T>
  requestAuthenticatedJson: <T>(method: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE', path: string, body?: unknown) => Promise<T>
  requestAuthenticatedFormData: <T>(path: string, formData: FormData) => Promise<T>
  requestAuthenticatedBlob: (path: string) => Promise<Blob>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<AuthUser | null>(null)
  const [accessToken, setAccessToken] = useState<string | null>(null)
  const [accessTokenExpiresAt, setAccessTokenExpiresAt] = useState<number | null>(null)
  const [restoreError, setRestoreError] = useState<string | null>(null)

  const retryRestore = useCallback(async () => {
    setStatus('loading')
    setRestoreError(null)
    try {
      const restored = await restoreAuthSession()
      setUser(restored?.user ?? null)
      setAccessToken(restored?.accessToken ?? null)
      setAccessTokenExpiresAt(restored ? Date.now() + restored.expiresIn * 1000 : null)
      setStatus(restored ? 'authenticated' : 'anonymous')
    } catch (error) {
      setUser(null)
      setAccessToken(null)
      setAccessTokenExpiresAt(null)
      setStatus('error')
      setRestoreError(error instanceof Error ? error.message : 'Unable to restore your session.')
    }
  }, [])

  useEffect(() => {
    void retryRestore()
  }, [retryRestore])

  const login = useCallback(async (input: { email: string; password: string }) => {
    setRestoreError(null)
    try {
      const response = await loginAccount(input)
      const current = await fetchCurrentUserWithRefresh(response.access_token, response.expires_in)
      setUser(current.user)
      setAccessToken(current.accessToken)
      setAccessTokenExpiresAt(Date.now() + current.expiresIn * 1000)
      setStatus('authenticated')
    } catch (error) {
      setUser(null)
      setAccessToken(null)
      setAccessTokenExpiresAt(null)
      setStatus('anonymous')
      throw error
    }
  }, [])

  const register = useCallback((input: { full_name: string; email: string; password: string }) =>
    registerAccount(input), [])

  const logout = useCallback(async () => {
    const priorUser = user
    const priorToken = accessToken
    setStatus('loading')
    try {
      await logoutSession()
      setUser(null)
      setAccessToken(null)
      setAccessTokenExpiresAt(null)
      setStatus('anonymous')
      setRestoreError(null)
    } catch (error) {
      setUser(priorUser)
      setAccessToken(priorToken)
      setStatus(priorUser ? 'authenticated' : 'anonymous')
      throw error
    }
  }, [accessToken, user])

  const requestAuthenticatedJson = useCallback(async <T,>(method: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE', path: string, body?: unknown): Promise<T> => {
    if (!accessToken) throw new AuthApiError('Your session has expired. Please sign in again.', 401)
    try {
      return await authenticatedRequest<T>(path, accessToken, method, body)
    } catch (error) {
      if (!(error instanceof AuthApiError) || error.status !== 401) throw error
      try {
        const refreshed = await refreshAccessToken()
        const currentUser = await fetchCurrentUser(refreshed.access_token)
        setUser(currentUser)
        setAccessToken(refreshed.access_token)
        setAccessTokenExpiresAt(Date.now() + refreshed.expires_in * 1000)
        return await authenticatedRequest<T>(path, refreshed.access_token, method, body)
      } catch (refreshError) {
        if (refreshError instanceof AuthApiError && (refreshError.status === 401 || refreshError.status === 403)) {
          setUser(null)
          setAccessToken(null)
          setAccessTokenExpiresAt(null)
          setStatus('anonymous')
        }
        throw refreshError
      }
    }
  }, [accessToken])

  const requestAuthenticatedFormData = useCallback(async <T,>(path: string, formData: FormData): Promise<T> => {
    if (!accessToken) throw new AuthApiError('Your session has expired. Please sign in again.', 401)
    try {
      return await authenticatedUpload<T>(path, accessToken, formData)
    } catch (error) {
      if (!(error instanceof AuthApiError) || error.status !== 401) throw error
      try {
        const refreshed = await refreshAccessToken()
        const currentUser = await fetchCurrentUser(refreshed.access_token)
        setUser(currentUser)
        setAccessToken(refreshed.access_token)
        setAccessTokenExpiresAt(Date.now() + refreshed.expires_in * 1000)
        return await authenticatedUpload<T>(path, refreshed.access_token, formData)
      } catch (refreshError) {
        if (refreshError instanceof AuthApiError && (refreshError.status === 401 || refreshError.status === 403)) {
          setUser(null)
          setAccessToken(null)
          setAccessTokenExpiresAt(null)
          setStatus('anonymous')
        }
        throw refreshError
      }
    }
  }, [accessToken])

  const requestAuthenticatedBlob = useCallback(async (path: string): Promise<Blob> => {
    if (!accessToken) throw new AuthApiError('Your session has expired. Please sign in again.', 401)
    try { return await authenticatedBlob(path, accessToken) }
    catch (error) {
      if (!(error instanceof AuthApiError) || error.status !== 401) throw error
      try {
        const refreshed = await refreshAccessToken()
        const currentUser = await fetchCurrentUser(refreshed.access_token)
        setUser(currentUser)
        setAccessToken(refreshed.access_token)
        setAccessTokenExpiresAt(Date.now() + refreshed.expires_in * 1000)
        return await authenticatedBlob(path, refreshed.access_token)
      } catch (refreshError) {
        if (refreshError instanceof AuthApiError && (refreshError.status === 401 || refreshError.status === 403)) {
          setUser(null); setAccessToken(null); setAccessTokenExpiresAt(null); setStatus('anonymous')
        }
        throw refreshError
      }
    }
  }, [accessToken])

  const getAuthenticatedJson = useCallback(<T,>(path: string) => requestAuthenticatedJson<T>('GET', path), [requestAuthenticatedJson])
  const postAuthenticatedJson = useCallback(<T,>(path: string, body: unknown) => requestAuthenticatedJson<T>('POST', path, body), [requestAuthenticatedJson])

  useEffect(() => {
    if (status !== 'authenticated' || accessTokenExpiresAt === null) return
    let cancelled = false
    let timer: number

    const renew = async () => {
      try {
        const refreshed = await refreshAccessToken()
        const currentUser = await fetchCurrentUser(refreshed.access_token)
        if (cancelled) return
        setUser(currentUser)
        setAccessToken(refreshed.access_token)
        setAccessTokenExpiresAt(Date.now() + refreshed.expires_in * 1000)
      } catch (error) {
        if (cancelled) return
        if (error instanceof AuthApiError && (error.status === 401 || error.status === 403)) {
          setUser(null)
          setAccessToken(null)
          setAccessTokenExpiresAt(null)
          setStatus('anonymous')
          return
        }
        const remaining = accessTokenExpiresAt - Date.now()
        if (remaining <= 0) {
          setStatus('error')
          setRestoreError(error instanceof Error ? error.message : 'Your session could not be renewed.')
          return
        }
        timer = window.setTimeout(() => void renew(), Math.min(5000, remaining))
      }
    }

    timer = window.setTimeout(() => void renew(), Math.max(0, accessTokenExpiresAt - Date.now() - 30_000))
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [accessTokenExpiresAt, status])

  const value: AuthContextValue = {
    status,
    user,
    accessToken,
    restoreError,
    login,
    register,
    logout,
    retryRestore,
    getAuthenticatedJson,
    postAuthenticatedJson,
    requestAuthenticatedJson,
    requestAuthenticatedFormData,
    requestAuthenticatedBlob,
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider.')
  return context
}

export function isUnauthorized(error: unknown): boolean {
  return error instanceof AuthApiError && (error.status === 401 || error.status === 403)
}
