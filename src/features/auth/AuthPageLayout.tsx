import { Command } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { ReactNode } from 'react'

export function AuthPageLayout({ children }: { children: ReactNode }) {
  return <main className="flex min-h-screen items-center justify-center bg-[#f7f8fc] px-4 py-10 sm:px-6">
    <div className="w-full max-w-[430px]">
      <Link to="/login" className="mx-auto mb-7 flex w-fit items-center gap-2.5" aria-label="TeamOS sign in">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-violet-400 to-indigo-500 shadow-md shadow-indigo-200">
          <Command size={19} className="text-white" />
        </span>
        <span className="text-[20px] font-bold tracking-[-0.045em] text-slate-900">team<span className="font-medium text-indigo-500">OS</span></span>
      </Link>
      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-panel sm:p-8">
        {children}
      </section>
      <p className="mt-5 text-center text-xs text-slate-400">A unified workspace for your team</p>
    </div>
  </main>
}
