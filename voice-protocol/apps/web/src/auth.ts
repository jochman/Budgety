import { VoiceProtocolClient } from '@voice-protocol/api-client';
import type { TokenResponse } from '@voice-protocol/shared-types';
import NextAuth, { type NextAuthConfig } from 'next-auth';
import Credentials from 'next-auth/providers/credentials';
import Google from 'next-auth/providers/google';

import { serverEnv } from '@/lib/env';

/**
 * Auth.js owns the browser session; the FastAPI service issues the bearer token
 * that the server-side proxy attaches to every API call. The token lives in the
 * encrypted Auth.js JWT cookie and is never sent to the browser.
 */

function apiClient(): VoiceProtocolClient {
  return new VoiceProtocolClient({ baseUrl: serverEnv.apiUrl });
}

function fromTokenResponse(response: TokenResponse) {
  return {
    id: response.user.id,
    email: response.user.email,
    name: response.user.name ?? response.user.email,
    image: response.user.avatar_url ?? null,
    apiToken: response.access_token,
    apiTokenExpires: Date.now() + response.expires_in * 1000,
    workspaces: response.workspaces,
  };
}

const providers: NextAuthConfig['providers'] = [
  Credentials({
    id: 'credentials',
    name: 'Email and password',
    credentials: {
      email: { label: 'Email', type: 'email' },
      password: { label: 'Password', type: 'password' },
    },
    async authorize(credentials) {
      const email = typeof credentials?.email === 'string' ? credentials.email : '';
      const password = typeof credentials?.password === 'string' ? credentials.password : '';
      if (!email || !password) return null;
      try {
        return fromTokenResponse(await apiClient().login({ email, password }));
      } catch {
        // Auth.js turns `null` into a generic CredentialsSignin error, which is
        // exactly the behaviour we want: no user enumeration.
        return null;
      }
    },
  }),
  Credentials({
    id: 'magic-link',
    name: 'Sign-in link',
    credentials: { token: { label: 'Token', type: 'text' } },
    async authorize(credentials) {
      const token = typeof credentials?.token === 'string' ? credentials.token : '';
      if (!token) return null;
      try {
        return fromTokenResponse(await apiClient().verifyMagicLink(token));
      } catch {
        return null;
      }
    },
  }),
];

if (serverEnv.googleEnabled) {
  providers.push(
    Google({
      clientId: process.env.AUTH_GOOGLE_ID,
      clientSecret: process.env.AUTH_GOOGLE_SECRET,
      allowDangerousEmailAccountLinking: false,
    }),
  );
}

export const authConfig: NextAuthConfig = {
  providers,
  session: { strategy: 'jwt', maxAge: 60 * 60 * 12 },
  pages: { signIn: '/signin', error: '/signin' },
  trustHost: true,
  callbacks: {
    async jwt({ token, user, account, profile }) {
      if (account?.provider === 'google' && profile?.email) {
        // The browser never sees this exchange, so the internal secret stays
        // server-side and Google identities map onto API users and workspaces.
        const exchanged = await apiClient().exchangeOAuth(
          {
            provider: 'google',
            provider_account_id: String(account.providerAccountId ?? profile.sub ?? profile.email),
            email: profile.email,
            name: (profile.name as string | undefined) ?? null,
            avatar_url: (profile.picture as string | undefined) ?? null,
          },
          serverEnv.internalAuthSecret,
        );
        token.userId = exchanged.user.id;
        token.apiToken = exchanged.access_token;
        token.apiTokenExpires = Date.now() + exchanged.expires_in * 1000;
        token.workspaces = exchanged.workspaces;
        token.name = exchanged.user.name ?? exchanged.user.email;
        token.email = exchanged.user.email;
        token.picture = exchanged.user.avatar_url ?? null;
        return token;
      }

      if (user?.apiToken) {
        token.userId = user.id;
        token.apiToken = user.apiToken;
        token.apiTokenExpires = user.apiTokenExpires;
        token.workspaces = user.workspaces ?? [];
      }
      return token;
    },

    session({ session, token }) {
      // `apiToken` is intentionally omitted: /api/auth/session is readable by
      // the browser, and the proxy reads the token straight from the JWT.
      session.user = {
        ...session.user,
        id: token.userId ?? '',
        name: token.name ?? session.user?.name ?? null,
        email: token.email ?? session.user?.email ?? '',
        image: token.picture ?? null,
      };
      session.workspaces = token.workspaces ?? [];
      session.expired = Boolean(token.apiTokenExpires && token.apiTokenExpires < Date.now());
      return session;
    },
  },
};

export const { handlers, signIn, signOut, auth } = NextAuth(authConfig);
