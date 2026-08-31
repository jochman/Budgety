'use client';

import type { MeetingListQuery } from '@voice-protocol/api-client';
import type { Meeting, MeetingCreate, MeetingUpdate } from '@voice-protocol/shared-types';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApi } from '@/hooks/use-api';
import { queryKeys } from '@/lib/query-keys';

export function useMeetings(query: MeetingListQuery = {}) {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.meetings(query),
    queryFn: () => api.listMeetings(query),
  });
}

export function useMeeting(meetingId: string, options: { refetchInterval?: number } = {}) {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.meeting(meetingId),
    queryFn: () => api.getMeeting(meetingId),
    refetchInterval: options.refetchInterval,
  });
}

export function useCreateMeeting() {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: MeetingCreate) => api.createMeeting(input),
    onSuccess: (meeting) => {
      queryClient.setQueryData(queryKeys.meeting(meeting.id), meeting);
      void queryClient.invalidateQueries({ queryKey: ['meetings'] });
    },
  });
}

export function useUpdateMeeting(meetingId: string) {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: MeetingUpdate) => api.updateMeeting(meetingId, input),
    onSuccess: (meeting: Meeting) => {
      queryClient.setQueryData(queryKeys.meeting(meetingId), meeting);
      void queryClient.invalidateQueries({ queryKey: ['meetings'] });
    },
  });
}

export function useDeleteMeeting() {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (meetingId: string) => api.deleteMeeting(meetingId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['meetings'] });
    },
  });
}

/** GDPR: remove the audio but keep the transcript and derived analysis. */
export function useDeleteRecording(meetingId: string) {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.deleteRecording(meetingId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.meeting(meetingId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.media(meetingId) });
    },
  });
}
