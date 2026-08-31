'use client';

import type { ProcessingJob, ProcessingStage, ProcessingStatus } from '@voice-protocol/shared-types';
import { PROCESSING_STAGES, STAGE_LABELS } from '@voice-protocol/shared-types';
import {
  AlertTriangle,
  Check,
  CircleDashed,
  Loader2,
  RefreshCw,
  SkipForward,
} from 'lucide-react';
import * as React from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Progress } from '@/components/ui/progress';
import { useRetryStage } from '@/hooks/use-pipeline-actions';
import { formatDuration, formatPercent } from '@/lib/format';
import { cn } from '@/lib/utils';

/** Which earlier stages a retry would reuse rather than recompute. */
const REUSE_NOTE: Record<ProcessingStage, string | null> = {
  preprocess: null,
  transcription: 'reuses the normalised audio',
  diarization: 'reuses the existing transcript',
  alignment: 'reuses transcription and diarization',
  analysis: 'reuses the transcript and speaker names',
};

function StageIcon({ status }: { status: ProcessingJob['status'] | 'pending' }) {
  switch (status) {
    case 'succeeded':
      return <Check className="size-4 text-success" aria-hidden />;
    case 'running':
      return <Loader2 className="size-4 animate-spin text-primary" aria-hidden />;
    case 'queued':
      return <Loader2 className="size-4 animate-spin text-muted-foreground" aria-hidden />;
    case 'failed':
      return <AlertTriangle className="size-4 text-destructive" aria-hidden />;
    case 'skipped':
      return <SkipForward className="size-4 text-muted-foreground" aria-hidden />;
    default:
      return <CircleDashed className="size-4 text-muted-foreground" aria-hidden />;
  }
}

function stageDetail(job: ProcessingJob | undefined): string {
  if (!job) return 'Waiting';
  switch (job.status) {
    case 'succeeded':
      return job.duration_seconds ? `Completed in ${formatDuration(job.duration_seconds)}` : 'Completed';
    case 'running':
      return formatPercent(job.progress);
    case 'queued':
      return 'Queued';
    case 'failed':
      return job.error ?? 'Failed';
    case 'skipped':
      return 'Skipped';
    default:
      return 'Waiting';
  }
}

export function ProcessingPanel({
  meetingId,
  status,
  streaming,
}: {
  meetingId: string;
  status: ProcessingStatus;
  streaming: boolean;
}) {
  const retry = useRetryStage(meetingId);
  const jobs = React.useMemo(
    () => new Map(status.jobs.map((job) => [job.stage, job])),
    [status.jobs],
  );

  const failed = status.status === 'failed';
  const diarizationFailed = status.diarization_outcome === 'failed';

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between gap-3 space-y-0 pb-3">
        <CardTitle>{failed ? 'Processing failed' : 'Processing your meeting'}</CardTitle>
        <div className="flex items-center gap-2">
          {status.elapsed_seconds ? (
            <span className="tabular text-xs text-muted-foreground">
              {formatDuration(status.elapsed_seconds)} elapsed
            </span>
          ) : null}
          <Badge variant={streaming ? 'success' : 'muted'} className="hidden sm:inline-flex">
            {streaming ? 'Live' : 'Polling'}
          </Badge>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        <Progress
          value={Math.round(status.progress * 100)}
          indicatorClassName={failed ? 'bg-destructive' : undefined}
        />

        <ol className="space-y-1">
          {PROCESSING_STAGES.map((stage) => {
            const job = jobs.get(stage);
            const jobStatus = job?.status ?? 'pending';
            const isFailed = jobStatus === 'failed';
            const isDone = jobStatus === 'succeeded';
            const canRetry = isFailed || isDone;

            return (
              <li
                key={stage}
                className={cn(
                  'flex items-center gap-3 rounded-md px-2 py-2',
                  isFailed && 'bg-destructive/8',
                  jobStatus === 'running' && 'bg-primary/6',
                )}
              >
                <StageIcon status={jobStatus} />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{STAGE_LABELS[stage]}</p>
                  <p
                    className={cn(
                      'truncate text-xs',
                      isFailed ? 'text-destructive' : 'text-muted-foreground',
                    )}
                  >
                    {stageDetail(job)}
                    {job && job.attempts > 1 ? ` · attempt ${job.attempts}` : ''}
                  </p>
                </div>

                {jobStatus === 'running' ? (
                  <span className="tabular text-xs text-muted-foreground">
                    {formatPercent(job?.progress ?? 0)}
                  </span>
                ) : null}

                {canRetry ? (
                  <Button
                    size="sm"
                    variant={isFailed ? 'default' : 'ghost'}
                    onClick={() => retry.mutate(stage)}
                    loading={retry.isPending && retry.variables === stage}
                  >
                    <RefreshCw /> Retry
                  </Button>
                ) : null}
              </li>
            );
          })}
        </ol>

        {failed ? (
          <div className="space-y-2 rounded-md border border-destructive/30 bg-destructive/6 p-3">
            <p className="text-sm font-medium text-destructive">
              {status.failure_reason ?? 'Processing stopped before it finished.'}
            </p>
            <p className="text-xs text-muted-foreground">
              {diarizationFailed
                ? 'Speaker separation failed. Retrying it reuses the existing transcript, so nothing is re-transcribed.'
                : 'Retry the failed stage above — earlier stages are reused and will not be recomputed.'}
            </p>
            <Button size="sm" variant="outline" onClick={() => retry.mutate(undefined)}>
              <RefreshCw /> Resume from the failed stage
            </Button>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">
            Retrying a later stage never re-runs an earlier one — for example, analysis{' '}
            {REUSE_NOTE.analysis}.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
