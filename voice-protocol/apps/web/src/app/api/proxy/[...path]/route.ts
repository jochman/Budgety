import { NextResponse } from 'next/server';

import { getApiToken } from '@/lib/api-token';
import { serverEnv } from '@/lib/env';

/**
 * Authenticated pass-through to the FastAPI service.
 *
 * The browser holds an httpOnly Auth.js cookie and never sees the API bearer
 * token. Responses are streamed, so Server-Sent Events, byte-range audio and
 * multi-megabyte exports all work without buffering in the Next.js process.
 */

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

/** Request headers worth forwarding; everything else is dropped deliberately. */
const FORWARD_REQUEST_HEADERS = [
  'accept',
  'accept-language',
  'content-type',
  'range',
  'if-none-match',
  'if-range',
];

const FORWARD_RESPONSE_HEADERS = [
  'content-type',
  'content-length',
  'content-range',
  'content-disposition',
  'accept-ranges',
  'cache-control',
  'etag',
  'x-request-id',
];

function unauthorized(): NextResponse {
  return NextResponse.json(
    { error: { code: 'UNAUTHENTICATED', message: 'Your session has expired. Sign in again.' } },
    { status: 401 },
  );
}

async function handle(
  request: Request,
  context: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const token = await getApiToken(request);
  if (!token) return unauthorized();

  const { path } = await context.params;
  const search = new URL(request.url).search;
  const target = `${serverEnv.apiUrl}/${path.map(encodeURIComponent).join('/')}${search}`;

  const headers = new Headers({ authorization: `Bearer ${token}` });
  for (const name of FORWARD_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  const method = request.method.toUpperCase();
  const hasBody = method !== 'GET' && method !== 'HEAD';

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      redirect: 'manual',
      cache: 'no-store',
    });
  } catch {
    return NextResponse.json(
      {
        error: {
          code: 'UPSTREAM_UNAVAILABLE',
          message: 'The Voice Protocol API is not reachable right now.',
        },
      },
      { status: 502 },
    );
  }

  const responseHeaders = new Headers();
  for (const name of FORWARD_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  if (upstream.headers.get('content-type')?.includes('text/event-stream')) {
    // Disable every layer of buffering between the worker and the browser.
    responseHeaders.set('cache-control', 'no-cache, no-transform');
    responseHeaders.set('connection', 'keep-alive');
    responseHeaders.set('x-accel-buffering', 'no');
  }

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

export const GET = handle;
export const POST = handle;
export const PATCH = handle;
export const PUT = handle;
export const DELETE = handle;
export const HEAD = handle;
