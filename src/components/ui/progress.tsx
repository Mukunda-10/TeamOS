import { cn } from '@/lib/utils'
export function Progress({ value, color = 'bg-indigo-500', className }: { value: number; color?: string; className?: string }) {
  return <div className={cn('h-2 w-full overflow-hidden rounded-full bg-slate-100', className)} role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
    <div className={cn('h-full rounded-full transition-all duration-500', color)} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
  </div>
}
