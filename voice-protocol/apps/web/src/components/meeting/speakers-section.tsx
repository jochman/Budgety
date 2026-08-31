'use client';

import type { Speaker } from '@voice-protocol/shared-types';
import { Loader2, Pause, Play, Sparkles, Users } from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';

import { SpeakerAvatar } from '@/components/meeting/speaker-avatar';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useApi } from '@/hooks/use-api';
import { useBulkRenameSpeakers } from '@/hooks/use-speakers';
import { formatDuration, formatTimestamp } from '@/lib/format';
import { usePlayerStore } from '@/stores/player';

/**
 * Plays the short voice sample the pipeline picked for a speaker.
 *
 * The sample streams from an authenticated endpoint through the Next.js proxy,
 * so the underlying object is never publicly reachable.
 */
function SampleButton({ meetingId, speaker }: { meetingId: string; speaker: Speaker }) {
  const api = useApi();
  const audioRef = React.useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = React.useState(false);
  const [loading, setLoading] = React.useState(false);
  const [failed, setFailed] = React.useState(false);

  const hasSample = speaker.sample_start !== null && speaker.sample_start !== undefined;

  const toggle = () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (audio.paused) {
      setLoading(true);
      void audio
        .play()
        .catch(() => {
          setFailed(true);
          setLoading(false);
        });
    } else {
      audio.pause();
    }
  };

  if (!hasSample) {
    return (
      <Button size="sm" variant="outline" disabled>
        No sample available
      </Button>
    );
  }

  return (
    <div className="flex items-center gap-2">
      {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
      <audio
        ref={audioRef}
        src={api.speakerSampleUrl(meetingId, speaker.id)}
        preload="none"
        data-testid={`speaker-sample-${speaker.diarization_label}`}
        onPlaying={() => {
          setPlaying(true);
          setLoading(false);
        }}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onError={() => {
          setFailed(true);
          setLoading(false);
        }}
      />
      <Button
        size="sm"
        variant="outline"
        onClick={toggle}
        aria-label={`Play voice sample for ${speaker.resolved_name}`}
      >
        {loading ? <Loader2 className="animate-spin" /> : playing ? <Pause /> : <Play />}
        {playing ? 'Pause sample' : 'Play sample'}
      </Button>
      {failed ? <span className="text-xs text-destructive">Sample unavailable</span> : null}
    </div>
  );
}

export function SpeakersSection({
  meetingId,
  speakers,
  isLoading,
}: {
  meetingId: string;
  speakers: Speaker[];
  isLoading: boolean;
}) {
  const bulkRename = useBulkRenameSpeakers(meetingId);
  const seek = usePlayerStore((state) => state.seek);
  const [names, setNames] = React.useState<Record<string, string>>({});

  // Re-seed the draft names whenever the server view changes (e.g. after a
  // re-analysis) without clobbering in-progress typing.
  const signature = speakers.map((speaker) => `${speaker.id}:${speaker.display_name ?? ''}`).join('|');
  React.useEffect(() => {
    setNames(
      Object.fromEntries(speakers.map((speaker) => [speaker.id, speaker.display_name ?? ''])),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature]);

  const dirty = speakers.some((speaker) => (names[speaker.id] ?? '') !== (speaker.display_name ?? ''));

  const apply = async (reanalyze: boolean) => {
    try {
      await bulkRename.mutateAsync({
        speakers: speakers.map((speaker) => ({
          id: speaker.id,
          display_name: (names[speaker.id] ?? '').trim() || null,
        })),
        reanalyze,
      });
      toast.success(
        reanalyze ? 'Names applied — regenerating the analysis' : 'Speaker names saved',
        {
          description: reanalyze
            ? 'The transcript and speaker detection are reused; only the derived outputs are rebuilt.'
            : undefined,
        },
      );
    } catch {
      toast.error('Could not save the speaker names');
    }
  };

  if (isLoading) {
    return <p className="text-sm text-muted-foreground">Loading speakers…</p>;
  }

  if (speakers.length === 0) {
    return (
      <EmptyState
        icon={Users}
        title="No speakers detected yet"
        description="Speakers appear once diarization and alignment have finished."
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-border bg-muted/30 px-4 py-3 text-sm text-muted-foreground">
        Listen to each sample, type the real name, then apply. Renaming never re-runs
        transcription or speaker detection — only the summary, protocol, decisions and action-item
        owners are regenerated.
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        {speakers.map((speaker) => (
          <Card key={speaker.id}>
            <CardContent className="space-y-3 p-4">
              <div className="flex items-start gap-3">
                <SpeakerAvatar
                  name={names[speaker.id] || speaker.resolved_name}
                  colorIndex={speaker.color_index}
                  className="size-10 text-xs"
                />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold">
                    {names[speaker.id] || speaker.diarization_label}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Detected as {speaker.diarization_label} ·{' '}
                    {formatDuration(speaker.speaking_seconds)} speaking ·{' '}
                    {speaker.segment_count} segments
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <SampleButton meetingId={meetingId} speaker={speaker} />
                {speaker.sample_start !== null && speaker.sample_start !== undefined ? (
                  <button
                    type="button"
                    onClick={() => seek(speaker.sample_start ?? 0)}
                    className="tabular focus-ring rounded px-1 text-xs text-muted-foreground hover:text-primary"
                  >
                    in context at {formatTimestamp(speaker.sample_start)}
                  </button>
                ) : null}
              </div>

              <div className="space-y-1.5">
                <Label htmlFor={`speaker-name-${speaker.id}`}>Name</Label>
                <Input
                  id={`speaker-name-${speaker.id}`}
                  value={names[speaker.id] ?? ''}
                  placeholder={speaker.diarization_label}
                  onChange={(event) =>
                    setNames((current) => ({ ...current, [speaker.id]: event.target.value }))
                  }
                />
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button
          onClick={() => void apply(true)}
          disabled={bulkRename.isPending}
          loading={bulkRename.isPending && bulkRename.variables?.reanalyze === true}
        >
          <Sparkles /> Apply names and regenerate analysis
        </Button>
        <Button
          variant="outline"
          onClick={() => void apply(false)}
          disabled={!dirty || bulkRename.isPending}
        >
          Save names only
        </Button>
        {dirty ? <span className="text-xs text-muted-foreground">Unsaved changes</span> : null}
      </div>
    </div>
  );
}
