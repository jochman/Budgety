import { ApiError, VoiceProtocolClient } from '@voice-protocol/api-client';
import { NextResponse } from 'next/server';
import { z } from 'zod';

import { serverEnv } from '@/lib/env';

/**
 * Requests a sign-in link. Outside production the API returns the token so
 * local development does not need an SMTP server; in production it is emailed
 * and the response only confirms that something was sent.
 */

export const runtime = 'nodejs';

const schema = z.object({ email: z.string().email() });

export async function POST(request: Request): Promise<NextResponse> {
  const parsed = schema.safeParse(await request.json().catch(() => null));
  if (!parsed.success) {
    return NextResponse.json(
      { error: { code: 'VALIDATION_ERROR', message: 'Enter a valid email address.' } },
      { status: 422 },
    );
  }

  const client = new VoiceProtocolClient({ baseUrl: serverEnv.apiUrl });
  try {
    const result = await client.requestMagicLink(parsed.data.email);
    return NextResponse.json({
      sent: result.sent,
      token: serverEnv.isProduction ? null : (result.token ?? null),
    });
  } catch (error) {
    if (error instanceof ApiError) {
      return NextResponse.json(
        { error: { code: error.code, message: error.message } },
        { status: error.status },
      );
    }
    return NextResponse.json(
      { error: { code: 'UPSTREAM_UNAVAILABLE', message: 'The API is not reachable right now.' } },
      { status: 502 },
    );
  }
}
