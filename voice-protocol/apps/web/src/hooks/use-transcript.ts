'use client';

import type {
  TranscriptQuery,
  TranscriptSegment,
  TranscriptSegmentUpdate,
} from '@voice-protocol/shared-types';
import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import { useApi } from '@/hooks/use-api';
import { queryKeys } from '@/lib/query-keys';

export const TRANSCRIPT_PAGE_SIZE = 200;

export function useTranscript(meetingId: string, query: TranscriptQuery = {}, enabled = true) {
  const api = useApi();
  const merged: TranscriptQuery = { limit: TRANSCRIPT_PAGE_SIZE, offset: 0, ...query };
  return useQuery({
    queryKey: queryKeys.transcript(meetingId, merged),
    queryFn: () => api.transcript(meetingId, merged),
    enabled,
    // Keeps the list on screen while a search term is being typed.
    placeholderData: keepPreviousData,
  });
}

/**
 * Pages the transcript instead of loading a multi-hour meeting in one request.
 * The rendered rows are virtualised on top of this.
 */
export function useInfiniteTranscript(
  meetingId: string,
  filters: Pick<TranscriptQuery, 'q' | 'speaker_id'> = {},
  enabled = true,
) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: queryKeys.transcript(meetingId, { ...filters, limit: TRANSCRIPT_PAGE_SIZE }),
    enabled,
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api.transcript(meetingId, {
        ...filters,
        limit: TRANSCRIPT_PAGE_SIZE,
        offset: pageParam,
      }),
    getNextPageParam: (lastPage) =>
      lastPage.has_more ? lastPage.offset + lastPage.items.length : undefined,
    placeholderData: keepPreviousData,
  });
}

export function useUpdateSegment(meetingId: string) {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ segmentId, ...input }: TranscriptSegmentUpdate & { segmentId: string }) =>
      api.updateSegment(meetingId, segmentId, input),
    onSuccess: (segment: TranscriptSegment) => {
      // Patch the segment in place across every cached page/filter combination.
      queryClient.setQueriesData<{ items: TranscriptSegment[] }>(
        { queryKey: ['meetings', meetingId, 'transcript'] },
        (previous) => {
          if (!previous) return previous;
          return {
            ...previous,
            items: previous.items.map((item) => (item.id === segment.id ? segment : item)),
          };
        },
      );
    },
  });
}
