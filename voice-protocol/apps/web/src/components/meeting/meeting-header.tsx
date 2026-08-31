'use client';

import type { Meeting } from '@voice-protocol/shared-types';
import { TEMPLATE_LABELS } from '@voice-protocol/shared-types';
import { ArrowLeft, Check, Clock, Globe, MoreVertical, Pencil, Sparkles, Trash2 } from 'lucide-react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import * as React from 'react';
import { toast } from 'sonner';

import { ExportMenu } from '@/components/meeting/export-menu';
import { StatusBadge } from '@/components/meeting/status-badge';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import { useDeleteMeeting, useDeleteRecording, useUpdateMeeting } from '@/hooks/use-meetings';
import { useReanalyze } from '@/hooks/use-pipeline-actions';
import { formatDate, formatDuration } from '@/lib/format';

export function MeetingHeader({ meeting }: { meeting: Meeting }) {
  const router = useRouter();
  const updateMeeting = useUpdateMeeting(meeting.id);
  const deleteMeeting = useDeleteMeeting();
  const deleteRecording = useDeleteRecording(meeting.id);
  const reanalyze = useReanalyze(meeting.id);

  const [editing, setEditing] = React.useState(false);
  const [title, setTitle] = React.useState(meeting.title);

  React.useEffect(() => setTitle(meeting.title), [meeting.title]);

  const saveTitle = async () => {
    const next = title.trim();
    if (!next || next === meeting.title) {
      setEditing(false);
      return;
    }
    try {
      await updateMeeting.mutateAsync({ title: next });
      setEditing(false);
    } catch {
      toast.error('Could not rename the meeting');
    }
  };

  return (
    <div className="border-b border-border bg-card/60 px-4 py-3 sm:px-6">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Button asChild variant="ghost" size="icon-sm" aria-label="Back to meetings">
          <Link href="/meetings">
            <ArrowLeft />
          </Link>
        </Button>

        {editing ? (
          <form
            className="flex min-w-0 flex-1 items-center gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void saveTitle();
            }}
          >
            <Input
              value={title}
              autoFocus
              aria-label="Meeting title"
              onChange={(event) => setTitle(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Escape') {
                  setTitle(meeting.title);
                  setEditing(false);
                }
              }}
              className="h-8 max-w-md"
            />
            <Button type="submit" size="icon-sm" aria-label="Save title" loading={updateMeeting.isPending}>
              <Check />
            </Button>
          </form>
        ) : (
          <div className="flex min-w-0 flex-1 items-center gap-1.5">
            <h1 className="truncate text-lg font-semibold tracking-tight">{meeting.title}</h1>
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label="Rename meeting"
              onClick={() => setEditing(true)}
            >
              <Pencil className="text-muted-foreground" />
            </Button>
          </div>
        )}

        <div className="flex items-center gap-2">
          <ExportMenu meetingId={meeting.id} />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label="Meeting actions">
                <MoreVertical />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-64">
              <DropdownMenuItem
                onSelect={() => {
                  reanalyze.mutate(undefined, {
                    onSuccess: () =>
                      toast.success('Regenerating the analysis', {
                        description: 'Transcription and speaker detection are reused.',
                      }),
                    onError: () => toast.error('Could not start the re-analysis'),
                  });
                }}
              >
                <Sparkles /> Regenerate analysis
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                disabled={!meeting.has_recording}
                onSelect={() => {
                  deleteRecording.mutate(undefined, {
                    onSuccess: () =>
                      toast.success('Recording deleted', {
                        description: 'The transcript and analysis are kept.',
                      }),
                    onError: () => toast.error('Could not delete the recording'),
                  });
                }}
              >
                <Trash2 /> Delete recording only
              </DropdownMenuItem>
              <DropdownMenuItem
                className="text-destructive focus:text-destructive"
                onSelect={() => {
                  deleteMeeting.mutate(meeting.id, {
                    onSuccess: () => {
                      toast.success('Meeting deleted');
                      router.push('/meetings');
                    },
                    onError: () => toast.error('Could not delete the meeting'),
                  });
                }}
              >
                <Trash2 /> Delete meeting and media
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 pl-10 text-xs text-muted-foreground">
        <StatusBadge status={meeting.status} />
        <span>{formatDate(meeting.created_at)}</span>
        <span className="inline-flex items-center gap-1">
          <Clock className="size-3.5" aria-hidden />
          {formatDuration(meeting.duration_seconds)}
        </span>
        <span className="inline-flex items-center gap-1">
          <Globe className="size-3.5" aria-hidden />
          {meeting.detected_language ?? meeting.language ?? 'auto'}
        </span>
        <Badge variant="outline">{TEMPLATE_LABELS[meeting.template_key] ?? meeting.template_key}</Badge>
        {meeting.diarization_outcome === 'failed' ? (
          <Badge variant="destructive">speaker detection failed</Badge>
        ) : null}
        {!meeting.has_recording ? <Badge variant="muted">recording deleted</Badge> : null}
      </div>
    </div>
  );
}
