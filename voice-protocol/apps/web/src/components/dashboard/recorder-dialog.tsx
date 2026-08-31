'use client';

import { Circle, Mic, Pause, Play, Square } from 'lucide-react';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { useMediaRecorder } from '@/hooks/use-media-recorder';
import { formatBytes, formatTimestamp } from '@/lib/format';
import { cn } from '@/lib/utils';

const BAR_COUNT = 28;

function LevelMeter({ level, active }: { level: number; active: boolean }) {
  return (
    <div className="flex h-12 items-end justify-center gap-[3px]" aria-hidden>
      {Array.from({ length: BAR_COUNT }, (_, index) => {
        // Centre bars react most strongly, giving a symmetric waveform look.
        const distance = Math.abs(index - (BAR_COUNT - 1) / 2) / ((BAR_COUNT - 1) / 2);
        const height = active ? Math.max(0.08, level * (1 - distance * 0.7)) : 0.08;
        return (
          <span
            key={index}
            className={cn(
              'w-1.5 rounded-full transition-[height] duration-75',
              active ? 'bg-primary' : 'bg-border',
            )}
            style={{ height: `${height * 100}%` }}
          />
        );
      })}
    </div>
  );
}

interface RecorderDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  busy: boolean;
  onComplete: (blob: Blob, filename: string, title: string) => Promise<void> | void;
}

export function RecorderDialog({ open, onOpenChange, busy, onComplete }: RecorderDialogProps) {
  const recorder = useMediaRecorder();
  const [title, setTitle] = React.useState('');
  const [result, setResult] = React.useState<{ blob: Blob; extension: string } | null>(null);

  React.useEffect(() => {
    if (!open) {
      recorder.reset();
      setResult(null);
      setTitle('');
    }
    // `recorder` is a stable bag of callbacks; re-running on every render would
    // reset an in-flight recording.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  React.useEffect(() => {
    if (open) void recorder.refreshDevices();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const handleStop = async () => {
    const stopped = await recorder.stop();
    if (stopped) setResult({ blob: stopped.blob, extension: stopped.extension });
  };

  const handleSave = async () => {
    if (!result) return;
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
    const name = `browser-recording-${stamp}.${result.extension}`;
    await onComplete(result.blob, name, title || 'Browser recording');
  };

  const canClose = !recorder.active && !busy;

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && !canClose) return;
        onOpenChange(next);
      }}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Record this meeting</DialogTitle>
          <DialogDescription>
            Audio is captured locally and uploaded when you stop. Keep this tab open while
            recording.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <div className="rounded-lg border border-border bg-muted/30 p-4">
            <LevelMeter level={recorder.level} active={recorder.state === 'recording'} />
            <p className="tabular mt-3 text-center text-2xl font-semibold">
              {formatTimestamp(recorder.elapsedSeconds)}
            </p>
            <p className="mt-1 text-center text-xs text-muted-foreground">
              {recorder.state === 'recording' ? (
                <span className="inline-flex items-center gap-1.5 text-destructive">
                  <Circle className="size-2.5 animate-pulse fill-current" aria-hidden /> Recording
                </span>
              ) : recorder.state === 'paused' ? (
                'Paused'
              ) : result ? (
                `Ready to upload — ${formatBytes(result.blob.size)}`
              ) : (
                'Not recording'
              )}
            </p>
          </div>

          {recorder.error ? <p className="text-sm text-destructive">{recorder.error}</p> : null}

          {recorder.devices.length > 1 && !recorder.active && !result ? (
            <div className="space-y-1.5">
              <Label htmlFor="microphone">Microphone</Label>
              <Select
                value={recorder.deviceId ?? recorder.devices[0]?.deviceId ?? ''}
                onValueChange={recorder.setDeviceId}
              >
                <SelectTrigger id="microphone">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {recorder.devices.map((device, index) => (
                    <SelectItem key={device.deviceId} value={device.deviceId}>
                      {device.label || `Microphone ${index + 1}`}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          ) : null}

          {result ? (
            <div className="space-y-1.5">
              <Label htmlFor="recording-title">Meeting title</Label>
              <Input
                id="recording-title"
                value={title}
                placeholder="Weekly engineering review"
                onChange={(event) => setTitle(event.target.value)}
              />
            </div>
          ) : null}

          <div className="flex flex-wrap justify-center gap-2">
            {!recorder.active && !result ? (
              <Button onClick={() => void recorder.start()} loading={recorder.state === 'requesting'}>
                <Mic /> Start recording
              </Button>
            ) : null}

            {recorder.state === 'recording' ? (
              <Button variant="outline" onClick={recorder.pause}>
                <Pause /> Pause
              </Button>
            ) : null}

            {recorder.state === 'paused' ? (
              <Button variant="outline" onClick={recorder.resume}>
                <Play /> Resume
              </Button>
            ) : null}

            {recorder.active ? (
              <Button variant="destructive" onClick={() => void handleStop()}>
                <Square /> Stop
              </Button>
            ) : null}

            {result ? (
              <Button
                variant="ghost"
                onClick={() => {
                  setResult(null);
                  recorder.reset();
                }}
              >
                Discard and record again
              </Button>
            ) : null}
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={!canClose}>
            Cancel
          </Button>
          <Button onClick={() => void handleSave()} disabled={!result || busy} loading={busy}>
            Upload and process
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
