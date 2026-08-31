'use client';

import { Play } from 'lucide-react';

import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { formatTimestamp } from '@/lib/format';
import { usePlayerStore } from '@/stores/player';
import { cn } from '@/lib/utils';

/**
 * Renders an evidence timestamp. Clicking seeks the meeting audio player to the
 * exact second the claim came from. When no evidence was found the API stores
 * `null` rather than a made-up timestamp, and we say so plainly.
 */
export function TimestampButton({
  seconds,
  className,
  label = 'Source',
}: {
  seconds: number | null | undefined;
  className?: string;
  label?: string;
}) {
  const seek = usePlayerStore((state) => state.seek);
  const available = usePlayerStore((state) => state.available);

  if (seconds === null || seconds === undefined) {
    return (
      <span className={cn('text-xs text-muted-foreground', className)} title="No transcript evidence was linked to this item">
        No source
      </span>
    );
  }

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={() => seek(seconds)}
          disabled={!available}
          className={cn(
            'tabular focus-ring inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium text-primary transition-colors',
            'hover:bg-primary/10 disabled:cursor-not-allowed disabled:text-muted-foreground disabled:hover:bg-transparent',
            className,
          )}
        >
          <Play className="size-3" aria-hidden />
          {formatTimestamp(seconds)}
        </button>
      </TooltipTrigger>
      <TooltipContent>
        {available ? `${label}: jump to ${formatTimestamp(seconds)}` : 'The recording is not available'}
      </TooltipContent>
    </Tooltip>
  );
}
