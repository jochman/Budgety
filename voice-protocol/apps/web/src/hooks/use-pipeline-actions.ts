'use client';

import type { ProcessRequest, ProcessingStage } from '@voice-protocol/shared-types';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import { useApi } from '@/hooks/use-api';
import { derivedKeys, queryKeys } from '@/lib/query-keys';

export function useStartProcessing(meetingId: string) {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: ProcessRequest = {}) => api.process(meetingId, input),
    onSuccess: (status) => {
      queryClient.setQueryData(queryKeys.processing(meetingId), status);
      void queryClient.invalidateQueries({ queryKey: queryKeys.meeting(meetingId) });
    },
  });
}

/**
 * Stage-scoped retry. Retrying diarization reuses the transcription output, and
 * retrying analysis reuses both transcription and diarization.
 */
export function useRetryStage(meetingId: string) {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (stage?: ProcessingStage) => api.retry(meetingId, stage),
    onSuccess: (status, stage) => {
      queryClient.setQueryData(queryKeys.processing(meetingId), status);
      void queryClient.invalidateQueries({ queryKey: queryKeys.meeting(meetingId) });
      toast.success(stage ? `Retrying ${stage.replace('_', ' ')}` : 'Resuming processing');
    },
    onError: () => toast.error('Could not restart that stage'),
  });
}

/** Regenerate derived outputs from the existing transcript and speaker names. */
export function useReanalyze(meetingId: string) {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.reanalyze(meetingId),
    onSuccess: (status) => {
      queryClient.setQueryData(queryKeys.processing(meetingId), status);
      for (const key of derivedKeys(meetingId)) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
    },
  });
}
