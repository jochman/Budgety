'use client';

import type { Speaker, TranscriptSegment } from '@voice-protocol/shared-types';
import { useVirtualizer } from '@tanstack/react-virtual';
import { Check, Copy, MessageSquareText, Pencil, Search, X } from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';

import { SpeakerAvatar } from '@/components/meeting/speaker-avatar';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { Textarea } from '@/components/ui/textarea';
import { useInfiniteTranscript, useUpdateSegment } from '@/hooks/use-transcript';
import { formatTimestamp } from '@/lib/format';
import { usePlayerStore } from '@/stores/player';
import { cn } from '@/lib/utils';

const ALL_SPEAKERS = '__all__';

/** Splits text on the search term so matches can be wrapped without dangerouslySetInnerHTML. */
export function highlightParts(text: string, term: string): { text: string; hit: boolean }[] {
  const needle = term.trim();
  if (!needle) return [{ text, hit: false }];

  const parts: { text: string; hit: boolean }[] = [];
  const lowerText = text.toLowerCase();
  const lowerNeedle = needle.toLowerCase();
  let cursor = 0;

  for (;;) {
    const index = lowerText.indexOf(lowerNeedle, cursor);
    if (index === -1) break;
    if (index > cursor) parts.push({ text: text.slice(cursor, index), hit: false });
    parts.push({ text: text.slice(index, index + needle.length), hit: true });
    cursor = index + needle.length;
  }
  if (cursor < text.length) parts.push({ text: text.slice(cursor), hit: false });
  return parts.length ? parts : [{ text, hit: false }];
}

interface SegmentRowProps {
  segment: TranscriptSegment;
  speakers: Speaker[];
  searchTerm: string;
  active: boolean;
  onSave: (input: { segmentId: string; text?: string; speaker_id?: string }) => Promise<unknown>;
}

function SegmentRow({ segment, speakers, searchTerm, active, onSave }: SegmentRowProps) {
  const seek = usePlayerStore((state) => state.seek);
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState(segment.text);
  const [saving, setSaving] = React.useState(false);

  const speaker = speakers.find((candidate) => candidate.id === segment.speaker_id);
  const name = segment.speaker_name ?? speaker?.resolved_name ?? 'Unknown speaker';

  const save = async () => {
    setSaving(true);
    try {
      await onSave({ segmentId: segment.id, text: draft });
      setEditing(false);
    } catch {
      toast.error('Could not save that edit');
    } finally {
      setSaving(false);
    }
  };

  const reassign = async (speakerId: string) => {
    try {
      await onSave({ segmentId: segment.id, speaker_id: speakerId });
      toast.success('Speaker reassigned for this segment');
    } catch {
      toast.error('Could not reassign the speaker');
    }
  };

  return (
    <div
      data-testid="transcript-segment"
      className={cn(
        'group flex gap-3 rounded-lg border border-transparent px-3 py-2.5 transition-colors',
        active ? 'border-primary/30 bg-primary/5' : 'hover:bg-accent/40',
      )}
    >
      <SpeakerAvatar name={name} colorIndex={speaker?.color_index ?? 0} />

      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-sm font-semibold">{name}</span>
          <button
            type="button"
            onClick={() => seek(segment.start_seconds)}
            className="tabular focus-ring rounded px-1 text-xs text-muted-foreground hover:text-primary"
            aria-label={`Play from ${formatTimestamp(segment.start_seconds)}`}
          >
            {formatTimestamp(segment.start_seconds)}
          </button>
          {segment.edited_by_user ? (
            <Badge variant="muted" className="text-[10px]">
              edited
            </Badge>
          ) : null}
          {segment.speaker_overridden ? (
            <Badge variant="outline" className="text-[10px]">
              speaker corrected
            </Badge>
          ) : null}

          <div className="ml-auto flex items-center gap-0.5 opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label="Copy segment"
              onClick={() => {
                void navigator.clipboard
                  ?.writeText(`[${formatTimestamp(segment.start_seconds)}] ${name}: ${segment.text}`)
                  .then(() => toast.success('Segment copied'))
                  .catch(() => toast.error('Clipboard is not available'));
              }}
            >
              <Copy />
            </Button>
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label="Edit segment"
              onClick={() => {
                setDraft(segment.text);
                setEditing((value) => !value);
              }}
            >
              <Pencil />
            </Button>
          </div>
        </div>

        {editing ? (
          <div className="mt-2 space-y-2">
            <Textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              rows={3}
              aria-label="Segment text"
              onKeyDown={(event) => {
                if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
                  event.preventDefault();
                  void save();
                }
                if (event.key === 'Escape') setEditing(false);
              }}
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" onClick={() => void save()} loading={saving}>
                <Check /> Save
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                <X /> Cancel
              </Button>
              {speakers.length > 1 ? (
                <Select value={segment.speaker_id ?? ''} onValueChange={(value) => void reassign(value)}>
                  <SelectTrigger className="ml-auto h-8 w-44 text-xs" aria-label="Reassign speaker">
                    <SelectValue placeholder="Reassign speaker" />
                  </SelectTrigger>
                  <SelectContent>
                    {speakers.map((candidate) => (
                      <SelectItem key={candidate.id} value={candidate.id}>
                        {candidate.resolved_name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              ) : null}
            </div>
            <p className="text-xs text-muted-foreground">
              Manually edited segments are preserved when the analysis is regenerated.
            </p>
          </div>
        ) : (
          <p className="mt-0.5 whitespace-pre-wrap text-sm leading-relaxed">
            {highlightParts(segment.text, searchTerm).map((part, index) =>
              part.hit ? (
                <mark key={index} className="hit">
                  {part.text}
                </mark>
              ) : (
                <React.Fragment key={index}>{part.text}</React.Fragment>
              ),
            )}
          </p>
        )}
      </div>
    </div>
  );
}

export function TranscriptSection({
  meetingId,
  speakers,
}: {
  meetingId: string;
  speakers: Speaker[];
}) {
  const [search, setSearch] = React.useState('');
  const [debounced, setDebounced] = React.useState('');
  const [speakerFilter, setSpeakerFilter] = React.useState<string>(ALL_SPEAKERS);

  React.useEffect(() => {
    const timer = setTimeout(() => setDebounced(search.trim()), 250);
    return () => clearTimeout(timer);
  }, [search]);

  const query = useInfiniteTranscript(meetingId, {
    q: debounced || undefined,
    speaker_id: speakerFilter === ALL_SPEAKERS ? undefined : speakerFilter,
  });
  const updateSegment = useUpdateSegment(meetingId);

  const segments = React.useMemo(
    () => query.data?.pages.flatMap((page) => page.items) ?? [],
    [query.data],
  );
  const total = query.data?.pages[0]?.total ?? 0;

  const currentTime = usePlayerStore((state) => state.currentTime);
  const activeId = React.useMemo(() => {
    const match = segments.find(
      (segment) => currentTime >= segment.start_seconds && currentTime < segment.end_seconds,
    );
    return match?.id ?? null;
  }, [currentTime, segments]);

  const scrollRef = React.useRef<HTMLDivElement | null>(null);
  const virtualizer = useVirtualizer({
    count: segments.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 96,
    overscan: 8,
  });

  // Fetch the next page as the user approaches the end of the loaded rows.
  const virtualItems = virtualizer.getVirtualItems();
  React.useEffect(() => {
    const last = virtualItems[virtualItems.length - 1];
    if (!last) return;
    if (last.index >= segments.length - 12 && query.hasNextPage && !query.isFetchingNextPage) {
      void query.fetchNextPage();
    }
  }, [query, segments.length, virtualItems]);

  const onSave = React.useCallback(
    (input: { segmentId: string; text?: string; speaker_id?: string }) =>
      updateSegment.mutateAsync(input),
    [updateSegment],
  );

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-0 flex-1">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search the transcript"
            aria-label="Search the transcript"
            className="pl-8"
          />
        </div>

        <Select value={speakerFilter} onValueChange={setSpeakerFilter}>
          <SelectTrigger className="w-full sm:w-52" aria-label="Filter by speaker">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL_SPEAKERS}>All speakers</SelectItem>
            {speakers.map((speaker) => (
              <SelectItem key={speaker.id} value={speaker.id}>
                {speaker.resolved_name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <p className="text-xs text-muted-foreground">
        {query.isLoading
          ? 'Loading transcript…'
          : `${total} ${total === 1 ? 'segment' : 'segments'}${debounced ? ` matching “${debounced}”` : ''}`}
      </p>

      {query.isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 8 }, (_, index) => (
            <Skeleton key={index} className="h-20" />
          ))}
        </div>
      ) : segments.length === 0 ? (
        <EmptyState
          icon={MessageSquareText}
          title={debounced ? 'Nothing matches that search' : 'No transcript yet'}
          description={
            debounced
              ? 'Try a shorter phrase or clear the speaker filter.'
              : 'The transcript appears once transcription and alignment finish.'
          }
        />
      ) : (
        <div
          ref={scrollRef}
          className="scrollbar-thin min-h-[24rem] flex-1 overflow-y-auto rounded-lg border border-border bg-card"
          data-testid="transcript-scroll"
        >
          <div style={{ height: virtualizer.getTotalSize(), position: 'relative', width: '100%' }}>
            {virtualItems.map((virtualRow) => {
              const segment = segments[virtualRow.index];
              if (!segment) return null;
              return (
                <div
                  key={segment.id}
                  ref={virtualizer.measureElement}
                  data-index={virtualRow.index}
                  style={{
                    position: 'absolute',
                    top: 0,
                    left: 0,
                    width: '100%',
                    transform: `translateY(${virtualRow.start}px)`,
                  }}
                >
                  <SegmentRow
                    segment={segment}
                    speakers={speakers}
                    searchTerm={debounced}
                    active={segment.id === activeId}
                    onSave={onSave}
                  />
                </div>
              );
            })}
          </div>
        </div>
      )}

      {query.isFetchingNextPage ? (
        <p className="text-center text-xs text-muted-foreground">Loading more…</p>
      ) : null}
    </div>
  );
}
