'use client';

import { PROTOCOL_TEMPLATES, TEMPLATE_LABELS } from '@voice-protocol/shared-types';
import type { ProtocolTemplateKey } from '@voice-protocol/shared-types';
import { FileAudio, Loader2, Mic, UploadCloud, X } from 'lucide-react';
import { useRouter } from 'next/navigation';
import * as React from 'react';
import { toast } from 'sonner';

import { RecorderDialog } from '@/components/dashboard/recorder-dialog';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Progress } from '@/components/ui/progress';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { useCreateMeeting } from '@/hooks/use-meetings';
import { useRecordingUpload } from '@/hooks/use-upload';
import { formatBytes, formatPercent } from '@/lib/format';
import { cn } from '@/lib/utils';

const ACCEPTED_EXTENSIONS = [
  'wav',
  'mp3',
  'm4a',
  'aac',
  'flac',
  'ogg',
  'oga',
  'opus',
  'mp4',
  'mov',
  'webm',
  'mkv',
  'm4v',
];

const ACCEPT_ATTRIBUTE = ACCEPTED_EXTENSIONS.map((extension) => `.${extension}`).join(',');

const SPEAKER_CHOICES = ['auto', '2', '3', '4', '5', 'custom'] as const;

function titleFromFilename(filename: string): string {
  const withoutExtension = filename.replace(/\.[^.]+$/, '');
  const cleaned = withoutExtension.replace(/[_-]+/g, ' ').trim();
  return cleaned ? cleaned.slice(0, 300) : 'Untitled meeting';
}

export function hasSupportedExtension(filename: string): boolean {
  const extension = filename.split('.').pop()?.toLowerCase() ?? '';
  return ACCEPTED_EXTENSIONS.includes(extension);
}

/**
 * `null` means "let diarization decide". Anything out of range is treated the
 * same way rather than being sent to the pipeline as a bogus constraint.
 */
export function resolveExpectedSpeakers(choice: string, custom: string): number | null {
  if (choice === 'auto') return null;
  const parsed = Number.parseInt(choice === 'custom' ? custom : choice, 10);
  return Number.isFinite(parsed) && parsed >= 1 && parsed <= 50 ? parsed : null;
}

export function NewMeetingPanel({ workspaceId }: { workspaceId?: string }) {
  const router = useRouter();
  const createMeeting = useCreateMeeting();
  const upload = useRecordingUpload();

  const [file, setFile] = React.useState<File | null>(null);
  const [title, setTitle] = React.useState('');
  const [template, setTemplate] = React.useState<ProtocolTemplateKey>('general');
  const [speakerChoice, setSpeakerChoice] = React.useState<string>('auto');
  const [customSpeakers, setCustomSpeakers] = React.useState('6');
  const [dragging, setDragging] = React.useState(false);
  const [recorderOpen, setRecorderOpen] = React.useState(false);

  const inputRef = React.useRef<HTMLInputElement | null>(null);
  const busy = createMeeting.isPending || upload.status === 'uploading' || upload.status === 'finalising';

  const acceptFile = React.useCallback((incoming: File) => {
    if (!hasSupportedExtension(incoming.name)) {
      toast.error('Unsupported file type', {
        description: `Upload one of: ${ACCEPTED_EXTENSIONS.join(', ')}.`,
      });
      return;
    }
    setFile(incoming);
    setTitle((current) => current || titleFromFilename(incoming.name));
  }, []);

  const expectedSpeakers = React.useMemo(
    () => resolveExpectedSpeakers(speakerChoice, customSpeakers),
    [customSpeakers, speakerChoice],
  );

  const startMeeting = async (source: Blob, filename: string, meetingTitle: string) => {
    const meeting = await createMeeting.mutateAsync({
      title: meetingTitle.trim() || titleFromFilename(filename),
      workspace_id: workspaceId,
      template_key: template,
      expected_speakers: expectedSpeakers,
    });

    const uploaded = await upload.upload(meeting.id, source, filename);
    if (!uploaded) return;

    toast.success('Processing started', {
      description: 'You can close this tab — processing continues on the server.',
    });
    router.push(`/meetings/${meeting.id}`);
  };

  const onSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!file) return;
    await startMeeting(file, file.name, title);
  };

  const progressPercent = upload.progress ? Math.round(upload.progress.ratio * 100) : 0;

  return (
    <Card>
      <CardContent className="p-5 sm:p-6">
        <form onSubmit={onSubmit} className="space-y-5">
          <div
            role="button"
            tabIndex={0}
            aria-label="Choose a recording to upload"
            onClick={() => inputRef.current?.click()}
            onKeyDown={(event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                inputRef.current?.click();
              }
            }}
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              const dropped = event.dataTransfer.files?.[0];
              if (dropped) acceptFile(dropped);
            }}
            className={cn(
              'focus-ring flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-10 text-center transition-colors',
              dragging ? 'border-primary bg-primary/5' : 'border-border hover:border-primary/50 hover:bg-accent/40',
            )}
          >
            <input
              ref={inputRef}
              type="file"
              accept={ACCEPT_ATTRIBUTE}
              className="sr-only"
              data-testid="recording-input"
              onChange={(event) => {
                const selected = event.target.files?.[0];
                if (selected) acceptFile(selected);
                event.target.value = '';
              }}
            />
            <div className="mb-3 flex size-11 items-center justify-center rounded-full bg-primary/10 text-primary">
              <UploadCloud className="size-5" aria-hidden />
            </div>
            <p className="text-sm font-medium">Drag a meeting recording here</p>
            <p className="mt-1 text-xs text-muted-foreground">
              or click to choose a file — audio or video, up to several hours
            </p>
          </div>

          {file ? (
            <div className="flex items-center gap-3 rounded-md border border-border bg-muted/40 px-3 py-2.5">
              <FileAudio className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{file.name}</p>
                <p className="text-xs text-muted-foreground">{formatBytes(file.size)}</p>
              </div>
              {!busy ? (
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  aria-label="Remove selected file"
                  onClick={() => setFile(null)}
                >
                  <X />
                </Button>
              ) : null}
            </div>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="meeting-title">Meeting title</Label>
              <Input
                id="meeting-title"
                value={title}
                placeholder="Weekly engineering review"
                onChange={(event) => setTitle(event.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="meeting-template">Protocol template</Label>
              <Select
                value={template}
                onValueChange={(value) => setTemplate(value as ProtocolTemplateKey)}
              >
                <SelectTrigger id="meeting-template">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PROTOCOL_TEMPLATES.map((key) => (
                    <SelectItem key={key} value={key}>
                      {TEMPLATE_LABELS[key]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="expected-speakers">Expected speakers</Label>
              <div className="flex gap-2">
                <Select value={speakerChoice} onValueChange={setSpeakerChoice}>
                  <SelectTrigger id="expected-speakers" className="flex-1">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {SPEAKER_CHOICES.map((choice) => (
                      <SelectItem key={choice} value={choice}>
                        {choice === 'auto' ? 'Auto' : choice === 'custom' ? 'Custom…' : choice}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {speakerChoice === 'custom' ? (
                  <Input
                    type="number"
                    min={1}
                    max={50}
                    value={customSpeakers}
                    aria-label="Custom speaker count"
                    onChange={(event) => setCustomSpeakers(event.target.value)}
                    className="w-24"
                  />
                ) : null}
              </div>
              <p className="text-xs text-muted-foreground">
                Leave on Auto unless you know exactly how many people spoke.
              </p>
            </div>
          </div>

          {upload.progress || upload.status === 'finalising' ? (
            <div className="space-y-1.5" data-testid="upload-progress">
              <Progress value={progressPercent} />
              <p className="text-xs text-muted-foreground">
                {upload.status === 'finalising' ? (
                  <span className="inline-flex items-center gap-1.5">
                    <Loader2 className="size-3 animate-spin" aria-hidden /> Validating the upload…
                  </span>
                ) : (
                  <>
                    Uploading directly to object storage —{' '}
                    {formatPercent(upload.progress?.ratio ?? 0)}
                    {upload.progress && upload.progress.partsTotal > 1
                      ? ` (part ${upload.progress.partsCompleted + 1} of ${upload.progress.partsTotal})`
                      : ''}
                  </>
                )}
              </p>
            </div>
          ) : null}

          {upload.error ? <p className="text-sm text-destructive">{upload.error}</p> : null}

          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" disabled={!file || busy} loading={busy}>
              Upload and process
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => setRecorderOpen(true)}
              disabled={busy}
            >
              <Mic /> Record in the browser
            </Button>
            {busy && upload.status === 'uploading' ? (
              <Button type="button" variant="ghost" onClick={upload.cancel}>
                Cancel
              </Button>
            ) : null}
          </div>
        </form>
      </CardContent>

      <RecorderDialog
        open={recorderOpen}
        onOpenChange={setRecorderOpen}
        busy={busy}
        onComplete={async (blob, filename, recordingTitle) => {
          setRecorderOpen(false);
          await startMeeting(blob, filename, recordingTitle);
        }}
      />
    </Card>
  );
}
