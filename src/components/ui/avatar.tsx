import { cn } from '@/lib/utils'
const colors: Record<string, string> = {
  violet: 'bg-violet-100 text-violet-700', blue: 'bg-sky-100 text-sky-700', amber: 'bg-amber-100 text-amber-800',
  rose: 'bg-rose-100 text-rose-700', teal: 'bg-teal-100 text-teal-700', indigo: 'bg-indigo-100 text-indigo-700', orange: 'bg-orange-100 text-orange-700',
}
export function Avatar({ initials, color = 'violet', size = 'md', className }: { initials: string; color?: string; size?: 'xs' | 'sm' | 'md' | 'lg'; className?: string }) {
  const dimensions = { xs: 'h-6 w-6 text-[9px]', sm: 'h-8 w-8 text-[10px]', md: 'h-9 w-9 text-[11px]', lg: 'h-12 w-12 text-sm' }
  return <span className={cn('inline-flex shrink-0 items-center justify-center rounded-full font-bold ring-2 ring-white', colors[color] ?? colors.violet, dimensions[size], className)}>{initials}</span>
}
