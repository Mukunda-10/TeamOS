import type { LucideIcon } from 'lucide-react'
import { ArrowUpRight } from 'lucide-react'
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'

export function StatCard({ label, value, change, detail, icon: Icon, tone = 'indigo' }: { label: string; value: string; change: string; detail: string; icon: LucideIcon; tone?: string }) {
  const tones: Record<string, string> = { indigo: 'bg-indigo-50 text-indigo-600', emerald: 'bg-emerald-50 text-emerald-600', amber: 'bg-amber-50 text-amber-700', rose: 'bg-rose-50 text-rose-600' }
  return <Card className="p-5 transition hover:-translate-y-0.5 hover:shadow-soft">
    <div className="flex items-start justify-between"><div><p className="text-xs font-medium text-slate-500">{label}</p><p className="mt-2 text-[27px] font-semibold tracking-[-0.05em] text-slate-900">{value}</p></div><span className={cn('flex h-10 w-10 items-center justify-center rounded-xl', tones[tone] ?? tones.indigo)}><Icon size={18} strokeWidth={1.8} /></span></div>
    <div className="mt-3 flex items-center gap-1.5 text-[11px]"><span className="inline-flex items-center gap-0.5 font-semibold text-emerald-600"><ArrowUpRight size={13} />{change}</span><span className="text-slate-400">{detail}</span></div>
  </Card>
}
