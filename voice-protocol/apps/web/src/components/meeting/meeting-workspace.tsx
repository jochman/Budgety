'use client';

import { isProcessing } from '@voice-protocol/shared-types';
import {
  FileText,
  Gavel,
  LayoutDashboard,
  ListChecks,
  MessageSquareText,
  Users,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import * as React from 'react';

import { ActionItemsSection } from '@/components/meeting/action-items-section';
import { AudioPlayer } from '@/components/meeting/audio-player';
import { EvidenceList } from '@/components/meeting/evidence-list';
import { MeetingHeader } from '@/components/meeting/meeting-header';
import { OverviewSection } from '@/components/meeting/overview-section';
import { ProcessingPanel } from '@/components/meeting/processing-panel';
import { SpeakersSection } from '@/components/meeting/speakers-section';
import { TranscriptSection } from '@/components/meeting/transcript-section';
import { EmptyState } from '@/components/ui/empty-state';
import { Markdown } from '@/components/ui/markdown';
import { Skeleton } from '@/components/ui/skeleton';
import { useActionItems, useAnalysis } from '@/hooks/use-analysis';
import { useMeeting } from '@/hooks/use-meetings';
import { useProcessingStatus } from '@/hooks/use-processing-status';
import { useSpeakers } from '@/hooks/use-speakers';
import { usePlayerStore } from '@/stores/player';
import { cn } from '@/lib/utils';

type SectionKey = 'overview' | 'protocol' | 'transcript' | 'actions' | 'decisions' | 'speakers';

const SECTIONS: { key: SectionKey; label: string; icon: LucideIcon }[] = [
  { key: 'overview', label: 'Overview', icon: LayoutDashboard },
  { key: 'protocol', label: 'Protocol', icon: FileText },
  { key: 'transcript', label: 'Transcript', icon: MessageSquareText },
  { key: 'actions', label: 'Action items', icon: ListChecks },
  { key: 'decisions', label: 'Decisions', icon: Gavel },
  { key: 'speakers', label: 'Speakers', icon: Users },
];

export function MeetingWorkspace({ meetingId }: { meetingId: string }) {
  const [section, setSection] = React.useState<SectionKey>('overview');
  const resetPlayer = usePlayerStore((state) => state.reset);

  React.useEffect(() => resetPlayer, [meetingId, resetPlayer]);

  const meetingQuery = useMeeting(meetingId);
  const meeting = meetingQuery.data;

  const { status, streaming } = useProcessingStatus(meetingId, Boolean(meeting));
  const running = meeting ? isProcessing(meeting.status) || meeting.status === 'queued' : false;
  const analysisReady = Boolean(meeting && meeting.status === 'completed');

  const speakersQuery = useSpeakers(meetingId, Boolean(meeting));
  const analysisQuery = useAnalysis(meetingId, Boolean(meeting));
  const actionItemsQuery = useActionItems(meetingId, Boolean(meeting));

  const speakers = speakersQuery.data ?? [];
  const analysis = analysisQuery.data ?? null;
  const actionItems = actionItemsQuery.data ?? [];

  if (meetingQuery.isLoading || !meeting) {
    return (
      <div className="mx-auto w-full max-w-6xl space-y-4 px-4 py-8 sm:px-6">
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-40" />
        <Skeleton className="h-64" />
      </div>
    );
  }

  const counts: Partial<Record<SectionKey, number>> = {
    actions: actionItems.length,
    decisions: analysis?.decisions.length ?? 0,
    speakers: speakers.length,
  };

  return (
    <div className="flex h-[calc(100dvh-3.5rem)] flex-col">
      <MeetingHeader meeting={meeting} />

      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <nav
          aria-label="Meeting sections"
          className="scrollbar-thin flex shrink-0 gap-1 overflow-x-auto border-b border-border px-3 py-2 lg:w-56 lg:flex-col lg:overflow-y-auto lg:border-b-0 lg:border-r lg:px-3 lg:py-4"
        >
          {SECTIONS.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              type="button"
              onClick={() => setSection(key)}
              aria-current={section === key ? 'page' : undefined}
              className={cn(
                'focus-ring flex shrink-0 items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors',
                section === key
                  ? 'bg-primary/10 text-primary'
                  : 'text-muted-foreground hover:bg-accent hover:text-foreground',
              )}
            >
              <Icon className="size-4" aria-hidden />
              {label}
              {counts[key] ? (
                <span className="tabular ml-auto hidden text-xs text-muted-foreground lg:inline">
                  {counts[key]}
                </span>
              ) : null}
            </button>
          ))}
        </nav>

        <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-5xl space-y-6 px-4 py-6 sm:px-6">
            {running || meeting.status === 'failed' ? (
              status ? (
                <ProcessingPanel meetingId={meetingId} status={status} streaming={streaming} />
              ) : (
                <Skeleton className="h-56" />
              )
            ) : null}

            {section === 'overview' ? (
              <OverviewSection
                meeting={meeting}
                analysis={analysis}
                speakers={speakers}
                actionItems={actionItems}
                onOpenSpeakers={() => setSection('speakers')}
              />
            ) : null}

            {section === 'protocol' ? (
              analysis?.protocol_markdown ? (
                <article className="rounded-lg border border-border bg-card p-5 sm:p-6">
                  <Markdown>{analysis.protocol_markdown}</Markdown>
                </article>
              ) : (
                <EmptyState
                  icon={FileText}
                  title="No protocol yet"
                  description={
                    analysisReady
                      ? 'The analysis finished without producing a protocol. Try regenerating it.'
                      : 'The protocol is written once the analysis stage completes.'
                  }
                />
              )
            ) : null}

            {section === 'transcript' ? (
              <TranscriptSection meetingId={meetingId} speakers={speakers} />
            ) : null}

            {section === 'actions' ? (
              <ActionItemsSection
                meetingId={meetingId}
                items={actionItems}
                speakers={speakers}
              />
            ) : null}

            {section === 'decisions' ? (
              <EvidenceList
                entries={analysis?.decisions ?? []}
                emptyIcon={Gavel}
                emptyTitle="No decisions recorded"
                emptyDescription="Nothing was stated clearly enough to record as a decision."
              />
            ) : null}

            {section === 'speakers' ? (
              <SpeakersSection
                meetingId={meetingId}
                speakers={speakers}
                isLoading={speakersQuery.isLoading}
              />
            ) : null}
          </div>
        </div>
      </div>

      <AudioPlayer meetingId={meetingId} hasRecording={meeting.has_recording} />
    </div>
  );
}
