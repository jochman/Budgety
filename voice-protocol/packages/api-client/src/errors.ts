import type { ApiErrorBody } from '@voice-protocol/shared-types';

/**
 * Every non-2xx API response becomes an `ApiError`. The API always answers with
 * `{ "error": { code, message, request_id } }`, so the UI can show the message
 * verbatim and the request id for support without leaking internals.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: Record<string, unknown> | null;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message || 'Request failed');
    this.name = 'ApiError';
    this.status = status;
    this.code = body.code || 'UNKNOWN';
    this.requestId = body.request_id ?? null;
    this.details = body.details ?? null;
  }

  get isAuthError(): boolean {
    return this.status === 401;
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }
}

export async function errorFromResponse(response: Response): Promise<ApiError> {
  let body: ApiErrorBody = {
    code: `HTTP_${response.status}`,
    message: response.statusText || 'Request failed',
  };
  try {
    const parsed = (await response.json()) as { error?: ApiErrorBody };
    if (parsed?.error?.message) {
      body = parsed.error;
    }
  } catch {
    // Non-JSON error body (proxy timeout, gateway error). Keep the default.
  }
  return new ApiError(response.status, body);
}
