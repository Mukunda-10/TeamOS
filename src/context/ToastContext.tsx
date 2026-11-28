import { createContext, useCallback, useContext, useState, type ReactNode } from 'react'
import { CheckCircle2, X } from 'lucide-react'

type ToastState = { message: string; id: number }
const ToastContext = createContext<(message: string) => void>(() => undefined)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<ToastState | null>(null)
  const notify = useCallback((message: string) => {
    const id = Date.now()
    setToast({ message, id })
    window.setTimeout(() => setToast((current) => current?.id === id ? null : current), 3000)
  }, [])

  return (
    <ToastContext.Provider value={notify}>
      {children}
      {toast && <div role="status" className="toast-enter fixed bottom-5 right-5 z-[100] flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-xl">
        <CheckCircle2 size={18} className="text-emerald-500" />
        <span className="text-sm font-medium text-slate-700">{toast.message}</span>
        <button aria-label="Dismiss notification" onClick={() => setToast(null)} className="ml-2 rounded-md p-1 text-slate-400 hover:bg-slate-100"><X size={15} /></button>
      </div>}
    </ToastContext.Provider>
  )
}

export function useToast() { return useContext(ToastContext) }
