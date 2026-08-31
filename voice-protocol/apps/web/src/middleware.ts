import { type NextRequest, NextResponse } from 'next/server';

/**
 * Cheap edge gate that keeps signed-out visitors off the app shell.
 *
 * It only checks that a session cookie exists — the API remains the sole
 * authority on authorization, and the proxy route validates the token on every
 * request.
 */

const SESSION_COOKIES = ['authjs.session-token', '__Secure-authjs.session-token'];

const PROTECTED_PREFIXES = ['/meetings', '/settings'];

export function middleware(request: NextRequest): NextResponse {
  const { pathname, search } = request.nextUrl;
  const needsSession = PROTECTED_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
  if (!needsSession) return NextResponse.next();

  const hasSession = SESSION_COOKIES.some((name) => request.cookies.has(name));
  if (hasSession) return NextResponse.next();

  const signIn = new URL('/signin', request.url);
  signIn.searchParams.set('callbackUrl', `${pathname}${search}`);
  return NextResponse.redirect(signIn);
}

export const config = {
  matcher: ['/meetings/:path*', '/settings/:path*'],
};
