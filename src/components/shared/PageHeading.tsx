import type { ReactNode } from 'react'
export function PageHeading({ title, description, action, eyebrow }: { title: string; description: string; action?: ReactNode; eyebrow?: string }) {
  return <div className="mb-7 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
    <div><p className="mb-1.5 text-[10px] font-bold uppercase tracking-[0.16em] text-indigo-500">{eyebrow ?? 'Your workspace'}</p><h1 className="text-[26px] font-semibold tracking-[-0.045em] text-slate-900 sm:text-[30px]">{title}</h1><p className="mt-1.5 max-w-2xl text-sm text-slate-500">{description}</p></div>
    {action && <div className="flex shrink-0 items-center gap-2">{action}</div>}
  </div>
}
