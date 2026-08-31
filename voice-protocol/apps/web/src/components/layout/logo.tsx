import { cn } from '@/lib/utils';

export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn('flex items-center gap-2', className)}>
      <span
        aria-hidden
        className="flex size-7 items-center justify-center rounded-md bg-primary text-primary-foreground shadow-sm"
      >
        <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
          <path d="M5 10v4" />
          <path d="M9 6v12" />
          <path d="M13 8.5v7" />
          <path d="M17 4.5v15" />
          <path d="M21 10v4" />
        </svg>
      </span>
      <span className="text-[15px] font-semibold tracking-tight">Voice Protocol</span>
    </span>
  );
}
