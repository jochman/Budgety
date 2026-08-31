import { VoiceProtocolClient } from '@voice-protocol/api-client';

/**
 * Browser-side API client.
 *
 * Requests go to the Next.js proxy route, which attaches the bearer token from
 * the httpOnly session cookie. No credential ever reaches client JavaScript.
 */
export const PROXY_BASE_URL = '/api/proxy';

let browserClient: VoiceProtocolClient | null = null;

export function getApiClient(): VoiceProtocolClient {
  if (!browserClient) {
    browserClient = new VoiceProtocolClient({ baseUrl: PROXY_BASE_URL });
  }
  return browserClient;
}

/** Absolute URL for media/sample elements that fetch through the proxy. */
export function proxyUrl(path: string): string {
  return `${PROXY_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`;
}
