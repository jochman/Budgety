import { ApiError, VoiceProtocolClient } from '@voice-protocol/api-client';
import { NextResponse } from 'next/server';
import { z } from 'zod';

import { serverEnv } from '@/lib/env';

/**
 * Registration is unauthenticated, so it cannot go through `/api/proxy`.
 * Auth.js signs the user in afterwards with the credentials provider.
 */

export const runtime = 'nodejs';

const schema = z.object({
  email: z.string().email(),
  password: z.string().min(8).max(200),
  name: z.string().max(200).optional(),
  workspace_name: z.string().max(200).optional(),
});

export async function POST(request: Request): Promise<NextResponse> {
  const parsed = schema.safeParse(await request.json().catch(() => null));
  if (!parsed.success) {
    return NextResponse.json(
      {
        error: {
          code: 'VALIDATION_ERROR',
          message: 'Enter a valid email address and a password of at least 8 characters.',
        },
      },
      { status: 422 },
    );
  }

  const client = new VoiceProtocolClient({ baseUrl: serverEnv.apiUrl });
  try {
    const result = await client.register(parsed.data);
    // The API token stays server-side; the client re-authenticates via Auth.js.
    return NextResponse.json({ ok: true, email: result.user.email }, { status: 201 });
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
