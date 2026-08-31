import { NextResponse } from 'next/server';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

/**
 * Liveness probe for the Next.js server itself. Deliberately does not reach the
 * API: a backend outage should not take the frontend pods out of rotation, it
 * should surface as an error state in the UI.
 */
export function GET() {
  return NextResponse.json({ status: 'ok', service: 'web' });
}
