import { getToken } from 'next-auth/jwt';

import { SESSION_COOKIE_NAME, serverEnv } from '@/lib/env';

/**
 * Read the API bearer token out of the encrypted Auth.js session cookie.
 *
 * The token never reaches the browser: only server-side code (the proxy route
 * and React Server Components) can call this.
 */
export async function getApiToken(request: Request): Promise<string | null> {
  const token = await getToken({
    req: request,
    secret: serverEnv.authSecret,
    salt: SESSION_COOKIE_NAME,
    cookieName: SESSION_COOKIE_NAME,
    secureCookie: serverEnv.useSecureCookies,
  });
  const apiToken = token?.apiToken;
  if (typeof apiToken !== 'string' || !apiToken) return null;
  if (typeof token?.apiTokenExpires === 'number' && token.apiTokenExpires < Date.now()) {
    return null;
  }
  return apiToken;
}
