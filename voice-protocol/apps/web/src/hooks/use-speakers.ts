'use client';

import type { SpeakerBulkRename } from '@voice-protocol/shared-types';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApi } from '@/hooks/use-api';
import { derivedKeys, queryKeys } from '@/lib/query-keys';

export function useSpeakers(meetingId: string, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.speakers(meetingId),
    queryFn: () => api.listSpeakers(meetingId),
    enabled,
  });
}

/**
 * Apply speaker names in one request, optionally kicking off a re-analysis.
 *
 * Renaming never re-runs FFmpeg, Whisper or pyannote — only the LLM-derived
 * outputs are regenerated, and only when the user asks for it.
 */
export function useBulkRenameSpeakers(meetingId: string) {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: SpeakerBulkRename) => api.bulkRenameSpeakers(meetingId, input),
    onSuccess: (speakers, variables) => {
      queryClient.setQueryData(queryKeys.speakers(meetingId), speakers);
      void queryClient.invalidateQueries({ queryKey: ['meetings', meetingId, 'transcript'] });
      if (variables.reanalyze) {
        for (const key of derivedKeys(meetingId)) {
          void queryClient.invalidateQueries({ queryKey: key });
        }
      }
    },
  });
}
