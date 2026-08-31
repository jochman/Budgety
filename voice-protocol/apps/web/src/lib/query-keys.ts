import type { MeetingListQuery } from '@voice-protocol/api-client';
import type { TranscriptQuery } from '@voice-protocol/shared-types';

/** Single source of truth for TanStack Query cache keys. */
export const queryKeys = {
  session: ['session'] as const,
  workspaces: ['workspaces'] as const,
  workspaceSettings: (workspaceId: string) => ['workspaces', workspaceId, 'settings'] as const,

  meetings: (query: MeetingListQuery = {}) => ['meetings', query] as const,
  meeting: (meetingId: string) => ['meetings', meetingId] as const,
  processing: (meetingId: string) => ['meetings', meetingId, 'processing'] as const,
  media: (meetingId: string) => ['meetings', meetingId, 'media'] as const,
  metrics: (meetingId: string) => ['meetings', meetingId, 'metrics'] as const,

  transcript: (meetingId: string, query: TranscriptQuery = {}) =>
    ['meetings', meetingId, 'transcript', query] as const,
  speakers: (meetingId: string) => ['meetings', meetingId, 'speakers'] as const,
  analysis: (meetingId: string) => ['meetings', meetingId, 'analysis'] as const,
  actionItems: (meetingId: string) => ['meetings', meetingId, 'action-items'] as const,
} as const;

/** Everything derived from the transcript, invalidated after a re-analysis. */
export function derivedKeys(meetingId: string) {
  return [
    queryKeys.meeting(meetingId),
    queryKeys.analysis(meetingId),
    queryKeys.actionItems(meetingId),
    queryKeys.speakers(meetingId),
    queryKeys.processing(meetingId),
  ];
}
