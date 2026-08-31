'use client';

import { ApiError } from '@voice-protocol/api-client';
import type { ActionItemCreate, ActionItemUpdate } from '@voice-protocol/shared-types';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApi } from '@/hooks/use-api';
import { queryKeys } from '@/lib/query-keys';

/** Returns `null` (rather than throwing) while the meeting has no analysis yet. */
export function useAnalysis(meetingId: string, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.analysis(meetingId),
    enabled,
    async queryFn() {
      try {
        return await api.analysis(meetingId);
      } catch (error) {
        if (error instanceof ApiError && error.isNotFound) return null;
        throw error;
      }
    },
  });
}

export function useActionItems(meetingId: string, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.actionItems(meetingId),
    queryFn: () => api.listActionItems(meetingId),
    enabled,
  });
}

function useInvalidateActionItems(meetingId: string) {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.actionItems(meetingId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.analysis(meetingId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.meeting(meetingId) });
  };
}

export function useCreateActionItem(meetingId: string) {
  const api = useApi();
  const invalidate = useInvalidateActionItems(meetingId);
  return useMutation({
    mutationFn: (input: ActionItemCreate) => api.createActionItem(meetingId, input),
    onSuccess: invalidate,
  });
}

export function useUpdateActionItem(meetingId: string) {
  const api = useApi();
  const invalidate = useInvalidateActionItems(meetingId);
  return useMutation({
    mutationFn: ({ itemId, ...input }: ActionItemUpdate & { itemId: string }) =>
      api.updateActionItem(meetingId, itemId, input),
    onSuccess: invalidate,
  });
}

export function useDeleteActionItem(meetingId: string) {
  const api = useApi();
  const invalidate = useInvalidateActionItems(meetingId);
  return useMutation({
    mutationFn: (itemId: string) => api.deleteActionItem(meetingId, itemId),
    onSuccess: invalidate,
  });
}
