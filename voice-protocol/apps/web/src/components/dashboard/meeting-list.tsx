'use client';

import { isProcessing } from '@voice-protocol/shared-types';
import { CalendarClock, Clock, FileAudio, Search, Users } from 'lucide-react';
import Link from 'next/link';
import * as React from 'react';

import { StatusBadge } from '@/components/meeting/status-badge';
import { Card, CardContent } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import { Progress } from '@/components/ui/progress';
import { Skeleton } from '@/components/ui/skeleton';
import { useMeetings } from '@/hooks/use-meetings';
import { formatDuration, formatRelative } from '@/lib/format';

const PAGE_SIZE = 24;

export function MeetingList({ workspaceId }: { workspaceId?: string }) {
  const [search, setSearch] = React.useState('');
  const [debounced, setDebounced] = React.useState('');

  React.useEffect(() => {
    const timer = setTimeout(() => setDebounced(search.trim()), 250);
    return () => clearTimeout(timer);
  }, [search]);

  const query = useMeetings({
    workspace_id: workspaceId,
    q: debounced || undefined,
    limit: PAGE_SIZE,
  });

  const meetings = query.data?.items ?? [];
  // Meetings still moving through the pipeline get a light refresh loop.
  const anyProcessing = meetings.some((meeting) => isProcessing(meeting.status));

  React.useEffect(() => {
    if (!anyProcessing) return undefined;
    const timer = setInterval(() => void query.refetch(), 5000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anyProcessing]);

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
          Recent meetings
        </h2>
        <div className="relative w-full sm:w-72">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search meetings"
            aria-label="Search meetings"
            className="pl-8"
          />
        </div>
      </div>

      {query.isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }, (_, index) => (
            <Skeleton key={index} className="h-32" />
          ))}
        </div>
      ) : meetings.length === 0 ? (
        <EmptyState
          icon={FileAudio}
          title={debounced ? 'No meetings match that search' : 'No meetings yet'}
          description={
            debounced
              ? 'Try a different title.'
              : 'Upload a recording or record in the browser to create your first protocol.'
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {meetings.map((meeting) => (
            <Link
              key={meeting.id}
              href={`/meetings/${meeting.id}`}
              className="focus-ring rounded-lg"
            >
              <Card className="h-full transition-shadow hover:shadow-md">
                <CardContent className="flex h-full flex-col gap-3 p-4">
                  <div className="flex items-start justify-between gap-2">
                    <p className="line-clamp-2 text-sm font-semibold leading-snug">
                      {meeting.title}
                    </p>
                    <StatusBadge status={meeting.status} />
                  </div>

                  {isProcessing(meeting.status) ? (
                    <Progress
                      value={Math.round(meeting.processing_progress * 100)}
                      className="h-1.5"
                    />
                  ) : null}

                  <div className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                    <span className="inline-flex items-center gap-1">
                      <CalendarClock className="size-3.5" aria-hidden />
                      {formatRelative(meeting.created_at)}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="size-3.5" aria-hidden />
                      {formatDuration(meeting.duration_seconds)}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Users className="size-3.5" aria-hidden />
                      {meeting.speaker_count} {meeting.speaker_count === 1 ? 'speaker' : 'speakers'}
                    </span>
                  </div>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
