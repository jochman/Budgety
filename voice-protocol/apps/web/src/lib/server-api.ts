import 'server-only';

import { VoiceProtocolClient } from '@voice-protocol/api-client';
import { cookies } from 'next/headers';

import { getApiToken } from '@/lib/api-token';
import { serverEnv } from '@/lib/env';

/**
 * API client for React Server Components and server actions. Talks straight to
 * FastAPI (no proxy hop) using the token from the current session cookie.
 */
export async function getServerApiClient(): Promise<VoiceProtocolClient | null> {
  const cookieStore = await cookies();
  const header = cookieStore
    .getAll()
    .map((cookie) => `${cookie.name}=${cookie.value}`)
    .join('; ');

  const token = await getApiToken(
    new Request('http://localhost/', { headers: { cookie: header } }),
  );
  if (!token) return null;

  return new VoiceProtocolClient({ baseUrl: serverEnv.apiUrl, token });
}
