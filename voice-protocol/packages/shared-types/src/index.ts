/**
 * Wire types for the Voice Protocol API (`/api/v1`).
 *
 * These mirror the Pydantic v2 schemas in `apps/api/app/schemas`. The API is the
 * single source of truth; `scripts/check-shared-types.py` fails CI when a
 * response model gains a field that is missing here.
 */

/* -------------------------------------------------------------------------- */
/* Enumerations                                                               */
/* -------------------------------------------------------------------------- */

export const MEETING_STATUSES = [
  'created',
  'uploaded',
  'queued',
  'preprocessing',
  'transcribing',
  'diarizing',
  'aligning',
  'analyzing',
  'completed',
  'failed',
] as const;
export type MeetingStatus = (typeof MEETING_STATUSES)[number];

export const PROCESSING_STAGES = [
  'preprocess',
  'transcription',
  'diarization',
  'alignment',
  'analysis',
] as const;
export type ProcessingStage = (typeof PROCESSING_STAGES)[number];

export const JOB_STATUSES = [
  'pending',
  'queued',
  'running',
  'succeeded',
  'failed',
  'skipped',
] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];

export const ACTION_ITEM_STATUSES = ['open', 'in_progress', 'done', 'cancelled'] as const;
export type ActionItemStatus = (typeof ACTION_ITEM_STATUSES)[number];

export const PROTOCOL_TEMPLATES = [
  'general',
  'engineering',
  'project_management',
  'customer',
] as const;
export type ProtocolTemplateKey = (typeof PROTOCOL_TEMPLATES)[number];

export const RETENTION_POLICIES = [
  'keep_forever',
  'delete_recording_after_days',
  'delete_everything_after_days',
] as const;
export type RetentionPolicy = (typeof RETENTION_POLICIES)[number];

export type WorkspaceRole = 'owner' | 'admin' | 'member';

/** Distinguishes a genuine single-speaker meeting from a failed pipeline. */
export type DiarizationOutcome = 'succeeded' | 'failed' | 'not_run';

export type ExportFormat = 'markdown' | 'json' | 'docx' | 'pdf';

/* -------------------------------------------------------------------------- */
/* Errors and pagination                                                      */
/* -------------------------------------------------------------------------- */

export interface ApiErrorBody {
  code: string;
  message: string;
  request_id?: string | null;
  details?: Record<string, unknown> | null;
}

export interface ApiErrorResponse {
  error: ApiErrorBody;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface OkResponse {
  ok: boolean;
}

/* -------------------------------------------------------------------------- */
/* Auth and workspaces                                                        */
/* -------------------------------------------------------------------------- */

export interface User {
  id: string;
  email: string;
  name?: string | null;
  avatar_url?: string | null;
}

export interface Workspace {
  id: string;
  name: string;
  slug: string;
  role?: WorkspaceRole | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
  workspaces: Workspace[];
}

export interface SessionResponse {
  user: User;
  workspaces: Workspace[];
}

export interface MagicLinkIssued {
  sent: boolean;
  /** Only returned outside production so local development needs no SMTP. */
  token?: string | null;
}

export interface WorkspaceSettings {
  id: string;
  name: string;
  retention_policy: RetentionPolicy;
  retention_days: number | null;
  default_template: ProtocolTemplateKey;
  default_language: string | null;
}

export interface WorkspaceSettingsUpdate {
  name?: string;
  retention_policy?: RetentionPolicy;
  retention_days?: number | null;
  default_template?: ProtocolTemplateKey;
}

/* -------------------------------------------------------------------------- */
/* Meetings                                                                   */
/* -------------------------------------------------------------------------- */

export interface Meeting {
  id: string;
  workspace_id: string;
  created_by?: string | null;
  title: string;
  description?: string | null;
  status: MeetingStatus;
  language?: string | null;
  detected_language?: string | null;
  duration_seconds?: number | null;
  recording_filename?: string | null;
  has_recording: boolean;
  processing_progress: number;
  processing_stage?: ProcessingStage | null;
  failure_reason?: string | null;
  failure_code?: string | null;
  template_key: ProtocolTemplateKey;
  expected_speakers?: number | null;
  diarization_outcome: DiarizationOutcome;
  speaker_count: number;
  decision_count: number;
  action_item_count: number;
  created_at: string;
  updated_at: string;
}

export interface MeetingListItem {
  id: string;
  title: string;
  status: MeetingStatus;
  duration_seconds?: number | null;
  processing_progress: number;
  processing_stage?: ProcessingStage | null;
  language?: string | null;
  speaker_count: number;
  created_at: string;
}

export interface MeetingCreate {
  title: string;
  workspace_id?: string;
  description?: string;
  language?: string;
  template_key?: ProtocolTemplateKey;
  expected_speakers?: number | null;
  min_speakers?: number | null;
  max_speakers?: number | null;
}

export interface MeetingUpdate {
  title?: string;
  description?: string | null;
  language?: string | null;
  template_key?: ProtocolTemplateKey;
  expected_speakers?: number | null;
  min_speakers?: number | null;
  max_speakers?: number | null;
}

export interface ProcessRequest {
  expected_speakers?: number | null;
  min_speakers?: number | null;
  max_speakers?: number | null;
  language?: string | null;
  template_key?: ProtocolTemplateKey;
}

export interface MediaUrl {
  url: string;
  expires_in: number;
}

/* -------------------------------------------------------------------------- */
/* Processing                                                                 */
/* -------------------------------------------------------------------------- */

export interface ProcessingJob {
  stage: ProcessingStage;
  status: JobStatus;
  progress: number;
  attempts: number;
  started_at?: string | null;
  completed_at?: string | null;
  duration_seconds?: number | null;
  error?: string | null;
  error_code?: string | null;
}

export interface ProcessingStatus {
  meeting_id: string;
  status: MeetingStatus;
  stage?: ProcessingStage | null;
  progress: number;
  failure_reason?: string | null;
  failure_code?: string | null;
  diarization_outcome: DiarizationOutcome;
  elapsed_seconds?: number | null;
  updated_at: string;
  jobs: ProcessingJob[];
}

/* -------------------------------------------------------------------------- */
/* Uploads                                                                    */
/* -------------------------------------------------------------------------- */

export interface PresignRequest {
  meeting_id: string;
  filename: string;
  content_type?: string | null;
  size_bytes: number;
  multipart?: boolean | null;
}

export interface PresignedPart {
  part_number: number;
  url: string;
}

export interface PresignResponse {
  object_key: string;
  upload_id?: string | null;
  multipart: boolean;
  part_size?: number | null;
  url?: string | null;
  parts: PresignedPart[];
  expires_in: number;
  headers: Record<string, string>;
}

export interface CompletedPart {
  part_number: number;
  etag: string;
}

export interface UploadCompleteRequest {
  object_key: string;
  upload_id?: string | null;
  parts?: CompletedPart[];
  filename?: string | null;
  content_type?: string | null;
  start_processing?: boolean;
}

export interface UploadAbortRequest {
  object_key: string;
  upload_id: string;
}

/* -------------------------------------------------------------------------- */
/* Speakers                                                                   */
/* -------------------------------------------------------------------------- */

export interface Speaker {
  id: string;
  meeting_id: string;
  diarization_label: string;
  display_name?: string | null;
  /** `display_name` when set, otherwise the raw diarization label. */
  resolved_name: string;
  color_index: number;
  sample_start?: number | null;
  sample_end?: number | null;
  speaking_seconds: number;
  segment_count: number;
}

export interface SpeakerBulkItem {
  id: string;
  display_name?: string | null;
}

export interface SpeakerBulkRename {
  speakers: SpeakerBulkItem[];
  reanalyze?: boolean;
}

/* -------------------------------------------------------------------------- */
/* Transcript                                                                 */
/* -------------------------------------------------------------------------- */

export interface TranscriptSegment {
  id: string;
  speaker_id?: string | null;
  speaker_name?: string | null;
  speaker_label?: string | null;
  sequence_number: number;
  start_seconds: number;
  end_seconds: number;
  text: string;
  confidence?: number | null;
  edited_by_user: boolean;
  speaker_overridden: boolean;
}

export interface TranscriptPage {
  meeting_id: string;
  items: TranscriptSegment[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface TranscriptSegmentUpdate {
  text?: string;
  speaker_id?: string;
}

export interface TranscriptQuery {
  q?: string;
  speaker_id?: string;
  start_after?: number;
  limit?: number;
  offset?: number;
}

/* -------------------------------------------------------------------------- */
/* Analysis                                                                   */
/* -------------------------------------------------------------------------- */

/** Fields shared by every evidence-linked analysis item. */
export interface EvidenceLinked {
  timestamp_seconds?: number | null;
  transcript_segment_id?: string | null;
  evidence_segment_ids?: string[] | null;
}

export interface Decision extends EvidenceLinked {
  id: string;
  text: string;
  is_explicit: boolean;
  confidence?: number | null;
}

export interface ActionItem extends EvidenceLinked {
  id: string;
  owner_speaker_id?: string | null;
  owner_name?: string | null;
  owner_text?: string | null;
  description: string;
  due_date?: string | null;
  due_date_text?: string | null;
  status: ActionItemStatus;
  is_explicit: boolean;
  external_ref?: Record<string, unknown> | null;
}

export interface ActionItemCreate {
  description: string;
  owner_speaker_id?: string | null;
  owner_text?: string | null;
  due_date?: string | null;
  status?: ActionItemStatus;
  timestamp_seconds?: number | null;
}

export interface ActionItemUpdate {
  description?: string;
  owner_speaker_id?: string | null;
  owner_text?: string | null;
  due_date?: string | null;
  due_date_text?: string | null;
  status?: ActionItemStatus;
}

export interface Risk extends EvidenceLinked {
  id: string;
  text: string;
  severity?: string | null;
}

export interface OpenQuestion extends EvidenceLinked {
  id: string;
  text: string;
}

export interface Topic {
  title: string;
  summary: string;
  timestamps?: number[];
}

export interface AnalysisParticipant {
  speaker_id?: string | null;
  name: string;
  role?: string | null;
}

export interface MeetingAnalysis {
  meeting_id: string;
  summary?: string | null;
  executive_summary?: string | null;
  protocol_markdown?: string | null;
  topics?: Topic[] | null;
  next_steps?: string[] | null;
  participants?: AnalysisParticipant[] | null;
  template_key: ProtocolTemplateKey;
  template_fields?: Record<string, unknown> | null;
  generated_at?: string | null;
  model_name?: string | null;
  provider?: string | null;
  prompt_version?: string | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
  decisions: Decision[];
  action_items: ActionItem[];
  risks: Risk[];
  open_questions: OpenQuestion[];
}

/* -------------------------------------------------------------------------- */
/* Display helpers shared by web and future clients                           */
/* -------------------------------------------------------------------------- */

export const STAGE_LABELS: Record<ProcessingStage, string> = {
  preprocess: 'Preparing audio',
  transcription: 'Transcribing',
  diarization: 'Detecting speakers',
  alignment: 'Aligning speakers',
  analysis: 'Generating protocol',
};

export const STATUS_LABELS: Record<MeetingStatus, string> = {
  created: 'Draft',
  uploaded: 'Uploaded',
  queued: 'Queued',
  preprocessing: 'Preparing audio',
  transcribing: 'Transcribing',
  diarizing: 'Detecting speakers',
  aligning: 'Aligning speakers',
  analyzing: 'Analysing',
  completed: 'Completed',
  failed: 'Failed',
};

export const ACTION_ITEM_STATUS_LABELS: Record<ActionItemStatus, string> = {
  open: 'Open',
  in_progress: 'In progress',
  done: 'Done',
  cancelled: 'Cancelled',
};

export const TEMPLATE_LABELS: Record<ProtocolTemplateKey, string> = {
  general: 'General meeting',
  engineering: 'Engineering meeting',
  project_management: 'Project management',
  customer: 'Customer meeting',
};

/** Terminal statuses: the pipeline will not move on its own from here. */
export const TERMINAL_STATUSES: readonly MeetingStatus[] = ['completed', 'failed'];

export function isTerminalStatus(status: MeetingStatus): boolean {
  return TERMINAL_STATUSES.includes(status);
}

export function isProcessing(status: MeetingStatus): boolean {
  return (
    status === 'queued' ||
    status === 'preprocessing' ||
    status === 'transcribing' ||
    status === 'diarizing' ||
    status === 'aligning' ||
    status === 'analyzing'
  );
}
