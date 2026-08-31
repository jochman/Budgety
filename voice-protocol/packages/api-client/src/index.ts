import type {
  ActionItem,
  ActionItemCreate,
  ActionItemUpdate,
  Decision,
  ExportFormat,
  MediaUrl,
  Meeting,
  MeetingAnalysis,
  MeetingCreate,
  MeetingListItem,
  MeetingUpdate,
  OkResponse,
  Page,
  PresignRequest,
  PresignResponse,
  ProcessingStatus,
  ProcessRequest,
  SessionResponse,
  Speaker,
  SpeakerBulkRename,
  TokenResponse,
  TranscriptPage,
  TranscriptQuery,
  TranscriptSegment,
  TranscriptSegmentUpdate,
  UploadAbortRequest,
  UploadCompleteRequest,
  Workspace,
  WorkspaceSettings,
  WorkspaceSettingsUpdate,
} from '@voice-protocol/shared-types';

import { HttpClient, type HttpClientOptions, type QueryValue } from './http';
import { uploadRecording, type UploadHandlers } from './upload';

export * from './errors';
export * from './http';
export * from './upload';

export interface MeetingListQuery {
  workspace_id?: string;
  q?: string;
  status?: string;
  limit?: number;
  offset?: number;
}

export interface ExportQuery {
  format?: ExportFormat;
  include_transcript?: boolean;
  include_timestamps?: boolean;
}

/**
 * Typed client for `/api/v1`.
 *
 * In the browser `baseUrl` points at the Next.js proxy route so the API token
 * stays in an httpOnly cookie; on the server it points straight at the API.
 */
export class VoiceProtocolClient {
  readonly http: HttpClient;

  constructor(options: HttpClientOptions) {
    this.http = new HttpClient(options);
  }

  /* ---------------------------------------------------------------- auth */

  register(body: {
    email: string;
    password: string;
    name?: string;
    workspace_name?: string;
  }): Promise<TokenResponse> {
    return this.http.post<TokenResponse>('/auth/register', body);
  }

  login(body: { email: string; password: string }): Promise<TokenResponse> {
    return this.http.post<TokenResponse>('/auth/login', body);
  }

  requestMagicLink(email: string): Promise<{ sent: boolean; token?: string | null }> {
    return this.http.post('/auth/magic-link', { email });
  }

  verifyMagicLink(token: string): Promise<TokenResponse> {
    return this.http.post<TokenResponse>('/auth/magic-link/verify', { token });
  }

  /** Server-to-server only: requires the internal secret header. */
  exchangeOAuth(
    body: {
      provider: string;
      provider_account_id: string;
      email: string;
      name?: string | null;
      avatar_url?: string | null;
    },
    internalSecret: string,
  ): Promise<TokenResponse> {
    return this.http.post<TokenResponse>('/auth/oauth/exchange', body, {
      headers: { 'x-internal-secret': internalSecret },
    });
  }

  session(): Promise<SessionResponse> {
    return this.http.get<SessionResponse>('/auth/session');
  }

  /* ---------------------------------------------------------- workspaces */

  listWorkspaces(): Promise<Workspace[]> {
    return this.http.get<Workspace[]>('/workspaces');
  }

  workspaceSettings(workspaceId: string): Promise<WorkspaceSettings> {
    return this.http.get<WorkspaceSettings>(`/workspaces/${workspaceId}/settings`);
  }

  updateWorkspaceSettings(
    workspaceId: string,
    body: WorkspaceSettingsUpdate,
  ): Promise<WorkspaceSettings> {
    return this.http.patch<WorkspaceSettings>(`/workspaces/${workspaceId}/settings`, body);
  }

  /* ------------------------------------------------------------ meetings */

  listMeetings(query: MeetingListQuery = {}): Promise<Page<MeetingListItem>> {
    return this.http.get<Page<MeetingListItem>>('/meetings', {
      query: query as Record<string, QueryValue>,
    });
  }

  createMeeting(body: MeetingCreate): Promise<Meeting> {
    return this.http.post<Meeting>('/meetings', body);
  }

  getMeeting(meetingId: string): Promise<Meeting> {
    return this.http.get<Meeting>(`/meetings/${meetingId}`);
  }

  updateMeeting(meetingId: string, body: MeetingUpdate): Promise<Meeting> {
    return this.http.patch<Meeting>(`/meetings/${meetingId}`, body);
  }

  deleteMeeting(meetingId: string): Promise<OkResponse> {
    return this.http.delete<OkResponse>(`/meetings/${meetingId}`);
  }

  restoreMeeting(meetingId: string): Promise<OkResponse> {
    return this.http.post<OkResponse>(`/meetings/${meetingId}/restore`);
  }

  /** GDPR: drop the audio, keep transcript and analysis. */
  deleteRecording(meetingId: string): Promise<OkResponse> {
    return this.http.delete<OkResponse>(`/meetings/${meetingId}/recording`);
  }

  mediaUrl(meetingId: string): Promise<MediaUrl> {
    return this.http.get<MediaUrl>(`/meetings/${meetingId}/media`);
  }

  meetingMetrics(meetingId: string): Promise<{ meeting_id: string; metrics: Record<string, unknown> }> {
    return this.http.get(`/meetings/${meetingId}/metrics`);
  }

  /* ---------------------------------------------------------- processing */

  /** Idempotent: returns the already running pipeline if one exists. */
  process(meetingId: string, body: ProcessRequest = {}): Promise<ProcessingStatus> {
    return this.http.post<ProcessingStatus>(`/meetings/${meetingId}/process`, body);
  }

  /** Retrying diarization or analysis never re-runs transcription. */
  retry(meetingId: string, stage?: string): Promise<ProcessingStatus> {
    return this.http.post<ProcessingStatus>(
      `/meetings/${meetingId}/retry`,
      stage ? { stage } : {},
    );
  }

  processingStatus(meetingId: string): Promise<ProcessingStatus> {
    return this.http.get<ProcessingStatus>(`/meetings/${meetingId}/processing`, {
      cache: 'no-store',
    });
  }

  /** URL of the Server-Sent Events progress stream. */
  processingStreamUrl(meetingId: string): string {
    return this.http.url(`/meetings/${meetingId}/processing/stream`);
  }

  /* ------------------------------------------------------------- uploads */

  presignUpload(body: PresignRequest): Promise<PresignResponse> {
    return this.http.post<PresignResponse>('/uploads/presign', body);
  }

  abortUpload(body: UploadAbortRequest): Promise<OkResponse> {
    return this.http.post<OkResponse>('/uploads/abort', body);
  }

  uploadComplete(meetingId: string, body: UploadCompleteRequest): Promise<Meeting> {
    return this.http.post<Meeting>(`/meetings/${meetingId}/upload-complete`, body);
  }

  /** Presign, push straight to S3/MinIO (multipart when large), then confirm. */
  uploadRecording(
    meetingId: string,
    file: Blob,
    filename: string,
    handlers?: UploadHandlers,
  ): Promise<Meeting> {
    return uploadRecording(
      {
        presign: (input) => this.presignUpload(input as PresignRequest),
        complete: (id, input) => this.uploadComplete(id, input),
        abort: (input) => this.abortUpload(input),
      },
      meetingId,
      file,
      filename,
      handlers,
    );
  }

  /* ---------------------------------------------------------- transcript */

  transcript(meetingId: string, query: TranscriptQuery = {}): Promise<TranscriptPage> {
    return this.http.get<TranscriptPage>(`/meetings/${meetingId}/transcript`, {
      query: query as Record<string, QueryValue>,
    });
  }

  updateSegment(
    meetingId: string,
    segmentId: string,
    body: TranscriptSegmentUpdate,
  ): Promise<TranscriptSegment> {
    return this.http.patch<TranscriptSegment>(
      `/meetings/${meetingId}/transcript/${segmentId}`,
      body,
    );
  }

  /* ------------------------------------------------------------ speakers */

  listSpeakers(meetingId: string): Promise<Speaker[]> {
    return this.http.get<Speaker[]>(`/meetings/${meetingId}/speakers`);
  }

  renameSpeaker(
    meetingId: string,
    speakerId: string,
    displayName: string | null,
  ): Promise<Speaker> {
    return this.http.patch<Speaker>(`/meetings/${meetingId}/speakers/${speakerId}`, {
      display_name: displayName,
    });
  }

  bulkRenameSpeakers(meetingId: string, body: SpeakerBulkRename): Promise<Speaker[]> {
    return this.http.patch<Speaker[]>(`/meetings/${meetingId}/speakers`, body);
  }

  speakerSampleUrl(meetingId: string, speakerId: string): string {
    return this.http.url(`/meetings/${meetingId}/speakers/${speakerId}/sample`);
  }

  /** Regenerate derived outputs only; ASR and diarization are reused. */
  reanalyze(meetingId: string): Promise<ProcessingStatus> {
    return this.http.post<ProcessingStatus>(`/meetings/${meetingId}/reanalyze`);
  }

  /* ------------------------------------------------------------ analysis */

  analysis(meetingId: string): Promise<MeetingAnalysis> {
    return this.http.get<MeetingAnalysis>(`/meetings/${meetingId}/analysis`);
  }

  listDecisions(meetingId: string): Promise<Decision[]> {
    return this.http.get<Decision[]>(`/meetings/${meetingId}/decisions`);
  }

  listActionItems(meetingId: string): Promise<ActionItem[]> {
    return this.http.get<ActionItem[]>(`/meetings/${meetingId}/action-items`);
  }

  createActionItem(meetingId: string, body: ActionItemCreate): Promise<ActionItem> {
    return this.http.post<ActionItem>(`/meetings/${meetingId}/action-items`, body);
  }

  updateActionItem(
    meetingId: string,
    itemId: string,
    body: ActionItemUpdate,
  ): Promise<ActionItem> {
    return this.http.patch<ActionItem>(`/meetings/${meetingId}/action-items/${itemId}`, body);
  }

  deleteActionItem(meetingId: string, itemId: string): Promise<OkResponse> {
    return this.http.delete<OkResponse>(`/meetings/${meetingId}/action-items/${itemId}`);
  }

  /* ------------------------------------------------------------- exports */

  exportUrl(meetingId: string, query: ExportQuery = {}): string {
    return this.http.url(`/meetings/${meetingId}/export`, query as Record<string, QueryValue>);
  }

  async exportMeeting(meetingId: string, query: ExportQuery = {}): Promise<Blob> {
    const response = await this.http.request('GET', `/meetings/${meetingId}/export`, {
      query: query as Record<string, QueryValue>,
      raw: true,
    });
    return response.blob();
  }
}

export function createClient(options: HttpClientOptions): VoiceProtocolClient {
  return new VoiceProtocolClient(options);
}
