import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva('inline-flex items-center rounded-full border px-2.5 py-1 text-[11px] font-semibold leading-none tracking-[0.01em]', {
  variants: {
    variant: {
      default: 'border-indigo-100 bg-indigo-50 text-indigo-700',
      success: 'border-emerald-100 bg-emerald-50 text-emerald-700',
      warning: 'border-amber-100 bg-amber-50 text-amber-700',
      danger: 'border-rose-100 bg-rose-50 text-rose-700',
      neutral: 'border-slate-200 bg-slate-50 text-slate-600',
      blue: 'border-sky-100 bg-sky-50 text-sky-700',
    },
  },
  defaultVariants: { variant: 'default' },
})
export interface BadgeProps extends React.HTMLAttributes<HTMLDivElement>, VariantProps<typeof badgeVariants> {}
export function Badge({ className, variant, ...props }: BadgeProps) { return <div className={cn(badgeVariants({ variant }), className)} {...props} /> }
