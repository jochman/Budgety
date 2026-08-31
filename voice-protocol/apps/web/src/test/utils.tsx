import type { VoiceProtocolClient } from '@voice-protocol/api-client';
import type {
  ActionItem,
  Meeting,
  ProcessingStatus,
  Speaker,
  TranscriptPage,
  TranscriptSegment,
} from '@voice-protocol/shared-types';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, type RenderOptions, type RenderResult } from '@testing-library/react';
import * as React from 'react';
import { vi } from 'vitest';

/** Query client with retries and background refetching switched off. */
export function createTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0, staleTime: 0, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  });
}

export function renderWithProviders(
  ui: React.ReactElement,
  options: RenderOptions & { queryClient?: QueryClient } = {},
): RenderResult & { queryClient: QueryClient } {
  const queryClient = options.queryClient ?? createTestQueryClient();
  const result = render(ui, {
    ...options,
    wrapper: ({ children }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    ),
  });
  return { ...result, queryClient };
}

/** Minimal stub of the API client; only the methods a test needs are supplied. */
export function createStubApi(overrides: Partial<VoiceProtocolClient> = {}): VoiceProtocolClient {
  const base = {
    listMeetings: vi.fn().mockResolvedValue({
      items: [],
      total: 0,
      limit: 24,
      offset: 0,
      has_more: false,
    }),
    getMeeting: vi.fn(),
    createMeeting: vi.fn(),
    uploadRecording: vi.fn(),
    processingStatus: vi.fn(),
    processingStreamUrl: vi.fn().mockReturnValue('/api/proxy/stream'),
    transcript: vi.fn(),
    updateSegment: vi.fn(),
    listSpeakers: vi.fn().mockResolvedValue([]),
    bulkRenameSpeakers: vi.fn(),
    speakerSampleUrl: vi.fn().mockReturnValue('/api/proxy/sample'),
    reanalyze: vi.fn(),
    retry: vi.fn(),
    analysis: vi.fn(),
    listActionItems: vi.fn().mockResolvedValue([]),
    createActionItem: vi.fn(),
    updateActionItem: vi.fn(),
    deleteActionItem: vi.fn(),
    mediaUrl: vi.fn().mockResolvedValue({ url: 'blob:audio', expires_in: 600 }),
    exportUrl: vi.fn().mockReturnValue('/api/proxy/export'),
  };
  return { ...base, ...overrides } as unknown as VoiceProtocolClient;
}

/* ----------------------------- Fixture factories ------------------------- */

export function makeMeeting(overrides: Partial<Meeting> = {}): Meeting {
  return {
    id: 'meeting-1',
    workspace_id: 'workspace-1',
    created_by: 'user-1',
    title: 'Weekly Engineering Review',
    description: null,
    status: 'completed',
    language: 'en',
    detected_language: 'en',
    duration_seconds: 3720,
    recording_filename: 'review.m4a',
    has_recording: true,
    processing_progress: 1,
    processing_stage: 'analysis',
    failure_reason: null,
    failure_code: null,
    template_key: 'engineering',
    expected_speakers: null,
    diarization_outcome: 'succeeded',
    speaker_count: 2,
    decision_count: 1,
    action_item_count: 1,
    created_at: '2026-08-01T09:00:00Z',
    updated_at: '2026-08-01T10:02:00Z',
    ...overrides,
  };
}

export function makeSpeaker(overrides: Partial<Speaker> = {}): Speaker {
  const label = overrides.diarization_label ?? 'SPEAKER_00';
  return {
    id: `speaker-${label}`,
    meeting_id: 'meeting-1',
    diarization_label: label,
    display_name: null,
    resolved_name: label,
    color_index: 0,
    sample_start: 12.5,
    sample_end: 22.5,
    speaking_seconds: 1122,
    segment_count: 48,
    ...overrides,
  };
}

export function makeSegment(overrides: Partial<TranscriptSegment> = {}): TranscriptSegment {
  return {
    id: 'segment-1',
    speaker_id: 'speaker-SPEAKER_00',
    speaker_name: 'SPEAKER_00',
    speaker_label: 'SPEAKER_00',
    sequence_number: 0,
    start_seconds: 134,
    end_seconds: 141,
    text: 'We should move the validation to Monday.',
    confidence: 0.94,
    edited_by_user: false,
    speaker_overridden: false,
    ...overrides,
  };
}

export function makeTranscriptPage(items: TranscriptSegment[]): TranscriptPage {
  return {
    meeting_id: 'meeting-1',
    items,
    total: items.length,
    limit: 200,
    offset: 0,
    has_more: false,
  };
}

export function makeActionItem(overrides: Partial<ActionItem> = {}): ActionItem {
  return {
    id: 'action-1',
    owner_speaker_id: 'speaker-SPEAKER_00',
    owner_name: 'Alex',
    owner_text: null,
    description: 'Prepare the software package',
    due_date: null,
    due_date_text: 'tomorrow',
    status: 'open',
    timestamp_seconds: 1874,
    transcript_segment_id: 'segment-1',
    evidence_segment_ids: ['segment-1'],
    is_explicit: true,
    external_ref: null,
    ...overrides,
  };
}

export function makeStatus(overrides: Partial<ProcessingStatus> = {}): ProcessingStatus {
  return {
    meeting_id: 'meeting-1',
    status: 'transcribing',
    stage: 'transcription',
    progress: 0.34,
    failure_reason: null,
    failure_code: null,
    diarization_outcome: 'not_run',
    elapsed_seconds: 128,
    updated_at: '2026-08-01T09:05:00Z',
    jobs: [
      {
        stage: 'preprocess',
        status: 'succeeded',
        progress: 1,
        attempts: 1,
        started_at: null,
        completed_at: null,
        duration_seconds: 12,
        error: null,
        error_code: null,
      },
      {
        stage: 'transcription',
        status: 'running',
        progress: 0.63,
        attempts: 1,
        started_at: null,
        completed_at: null,
        duration_seconds: null,
        error: null,
        error_code: null,
      },
    ],
    ...overrides,
  };
}
