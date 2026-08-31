'use client';

import type { LucideIcon } from 'lucide-react';

import { TimestampButton } from '@/components/meeting/timestamp-button';
import { Badge } from '@/components/ui/badge';
import { EmptyState } from '@/components/ui/empty-state';

export interface EvidenceEntry {
  id: string;
  text: string;
  timestamp_seconds?: number | null;
  is_explicit?: boolean;
  severity?: string | null;
}

/**
 * Shared renderer for decisions, risks and open questions.
 *
 * Every entry shows its source timestamp so a claim can be checked against the
 * audio; when the pipeline could not tie an item to a transcript segment it
 * says "No source" rather than inventing one.
 */
export function EvidenceList({
  entries,
  emptyTitle,
  emptyDescription,
  emptyIcon,
}: {
  entries: EvidenceEntry[];
  emptyTitle: string;
  emptyDescription: string;
  emptyIcon?: LucideIcon;
}) {
  if (entries.length === 0) {
    return <EmptyState icon={emptyIcon} title={emptyTitle} description={emptyDescription} />;
  }

  return (
    <ul className="divide-y divide-border rounded-lg border border-border">
      {entries.map((entry) => (
        <li key={entry.id} className="flex flex-wrap items-start gap-3 px-4 py-3">
          <p className="min-w-0 flex-1 text-sm leading-relaxed">{entry.text}</p>
          <div className="flex shrink-0 items-center gap-2">
            {entry.severity ? (
              <Badge variant={entry.severity === 'high' ? 'destructive' : 'warning'}>
                {entry.severity}
              </Badge>
            ) : null}
            {entry.is_explicit === false ? (
              <Badge variant="outline" className="text-[10px]">
                inferred
              </Badge>
            ) : null}
            <TimestampButton seconds={entry.timestamp_seconds} />
          </div>
        </li>
      ))}
    </ul>
  );
}
