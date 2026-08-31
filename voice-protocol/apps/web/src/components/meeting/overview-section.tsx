'use client';

import type {
  ActionItem,
  Meeting,
  MeetingAnalysis,
  Speaker,
} from '@voice-protocol/shared-types';
import {
  CircleHelp,
  ClipboardList,
  Clock,
  Gavel,
  ListChecks,
  ShieldAlert,
  Users,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

import { EvidenceList } from '@/components/meeting/evidence-list';
import { SpeakerAvatar } from '@/components/meeting/speaker-avatar';
import { TimestampButton } from '@/components/meeting/timestamp-button';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { formatDateTime, formatDuration } from '@/lib/format';

function Metric({
  icon: Icon,
  label,
  value,
}: {
  icon: LucideIcon;
  label: string;
  value: string | number;
}) {
  return (
    <Card>
      <CardContent className="flex items-center gap-3 p-4">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
          <Icon className="size-4" aria-hidden />
        </span>
        <div className="min-w-0">
          <p className="text-xs text-muted-foreground">{label}</p>
          <p className="truncate text-lg font-semibold leading-tight">{value}</p>
        </div>
      </CardContent>
    </Card>
  );
}

export function OverviewSection({
  meeting,
  analysis,
  speakers,
  actionItems,
  onOpenSpeakers,
}: {
  meeting: Meeting;
  analysis: MeetingAnalysis | null;
  speakers: Speaker[];
  actionItems: ActionItem[];
  onOpenSpeakers: () => void;
}) {
  const unnamed = speakers.filter((speaker) => !speaker.display_name);

  return (
    <div className="space-y-6">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Metric icon={Clock} label="Duration" value={formatDuration(meeting.duration_seconds)} />
        <Metric icon={Users} label="Speakers" value={speakers.length} />
        <Metric icon={Gavel} label="Decisions" value={analysis?.decisions.length ?? 0} />
        <Metric icon={ListChecks} label="Action items" value={actionItems.length} />
      </div>

      {unnamed.length > 0 ? (
        <Card className="border-primary/30 bg-primary/5">
          <CardContent className="flex flex-wrap items-center gap-3 p-4">
            <div className="flex -space-x-2">
              {unnamed.slice(0, 5).map((speaker) => (
                <SpeakerAvatar
                  key={speaker.id}
                  name={speaker.diarization_label}
                  colorIndex={speaker.color_index}
                  className="ring-2 ring-background"
                />
              ))}
            </div>
            <p className="min-w-0 flex-1 text-sm">
              {unnamed.length} {unnamed.length === 1 ? 'speaker still uses' : 'speakers still use'}{' '}
              the detected label. Naming them updates the participant list, protocol and
              action-item owners.
            </p>
            <button
              type="button"
              onClick={onOpenSpeakers}
              className="focus-ring rounded-md text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Name speakers
            </button>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle>Summary</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {analysis?.executive_summary ? (
            <p className="text-[15px] leading-relaxed">{analysis.executive_summary}</p>
          ) : null}
          {analysis?.summary ? (
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-muted-foreground">
              {analysis.summary}
            </p>
          ) : null}
          {!analysis?.summary && !analysis?.executive_summary ? (
            <EmptyState
              icon={ClipboardList}
              title="No summary yet"
              description="The summary appears once the analysis stage completes."
            />
          ) : null}

          {analysis?.generated_at ? (
            <p className="border-t border-border pt-3 text-xs text-muted-foreground">
              Generated {formatDateTime(analysis.generated_at)}
              {analysis.model_name ? ` · ${analysis.model_name}` : ''}
              {analysis.provider ? ` via ${analysis.provider}` : ''}
              {analysis.prompt_version ? ` · prompt ${analysis.prompt_version}` : ''}
            </p>
          ) : null}
        </CardContent>
      </Card>

      {analysis?.participants && analysis.participants.length > 0 ? (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Participants</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {analysis.participants.map((participant, index) => (
              <Badge key={`${participant.name}-${index}`} variant="secondary">
                {participant.name}
                {participant.role ? ` · ${participant.role}` : ''}
              </Badge>
            ))}
          </CardContent>
        </Card>
      ) : null}

      {analysis?.topics && analysis.topics.length > 0 ? (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Topics</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {analysis.topics.map((topic, index) => (
              <div key={`${topic.title}-${index}`} className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-medium">{topic.title}</p>
                  {topic.timestamps?.slice(0, 3).map((timestamp) => (
                    <TimestampButton key={timestamp} seconds={timestamp} />
                  ))}
                </div>
                <p className="text-sm leading-relaxed text-muted-foreground">{topic.summary}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}

      <section className="space-y-3">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
          Decisions
        </h3>
        <EvidenceList
          entries={analysis?.decisions ?? []}
          emptyIcon={Gavel}
          emptyTitle="No decisions recorded"
          emptyDescription="Nothing in this meeting was stated clearly enough to record as a decision."
        />
      </section>

      <section className="space-y-3">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
          Risks
        </h3>
        <EvidenceList
          entries={analysis?.risks ?? []}
          emptyIcon={ShieldAlert}
          emptyTitle="No risks flagged"
          emptyDescription="No blockers or risks were raised."
        />
      </section>

      <section className="space-y-3">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
          Open questions
        </h3>
        <EvidenceList
          entries={analysis?.open_questions ?? []}
          emptyIcon={CircleHelp}
          emptyTitle="No open questions"
          emptyDescription="Everything raised was answered during the meeting."
        />
      </section>

      {analysis?.next_steps && analysis.next_steps.length > 0 ? (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle>Next steps</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="ml-5 list-disc space-y-1.5 text-sm">
              {analysis.next_steps.map((step, index) => (
                <li key={index}>{step}</li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
