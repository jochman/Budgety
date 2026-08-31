/**
 * Server-side environment access.
 *
 * Nothing here may be imported from a client component: these values include
 * the internal auth secret shared with the API.
 */

function required(name: string, fallback?: string): string {
  const value = process.env[name] ?? fallback;
  if (!value) {
    throw new Error(
      `Missing required environment variable ${name}. See .env.example for the full list.`,
    );
  }
  return value;
}

export const serverEnv = {
  /** Internal base URL of the FastAPI service, including the version prefix. */
  get apiUrl(): string {
    const base = process.env.API_INTERNAL_URL ?? 'http://localhost:8000';
    return `${base.replace(/\/$/, '')}/api/v1`;
  },

  get authSecret(): string {
    return required('AUTH_SECRET', process.env.NEXTAUTH_SECRET);
  },

  /** Shared with the API so Auth.js can exchange a verified OAuth identity. */
  get internalAuthSecret(): string {
    return required('INTERNAL_AUTH_SECRET');
  },

  get googleEnabled(): boolean {
    return Boolean(process.env.AUTH_GOOGLE_ID && process.env.AUTH_GOOGLE_SECRET);
  },

  get isProduction(): boolean {
    return process.env.NODE_ENV === 'production';
  },

  /** Secure cookie prefix must match how the app is actually served. */
  get useSecureCookies(): boolean {
    const url = process.env.NEXTAUTH_URL ?? process.env.AUTH_URL;
    if (url) return url.startsWith('https://');
    return process.env.NODE_ENV === 'production';
  },
} as const;

export const SESSION_COOKIE_NAME = serverEnv.useSecureCookies
  ? '__Secure-authjs.session-token'
  : 'authjs.session-token';
