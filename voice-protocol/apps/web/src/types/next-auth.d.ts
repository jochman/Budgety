import type { Workspace } from '@voice-protocol/shared-types';
import type { DefaultSession } from 'next-auth';

declare module 'next-auth' {
  interface Session {
    user: DefaultSession['user'] & {
      id: string;
    };
    workspaces: Workspace[];
    /** Set when the API token has expired and the user has to sign in again. */
    expired?: boolean;
  }

  interface User {
    id?: string;
    apiToken?: string;
    apiTokenExpires?: number;
    workspaces?: Workspace[];
  }
}

declare module 'next-auth/jwt' {
  interface JWT {
    userId?: string;
    /**
     * API bearer token. Deliberately never surfaced through the `session`
     * callback: only the server-side proxy route reads it.
     */
    apiToken?: string;
    apiTokenExpires?: number;
    workspaces?: Workspace[];
  }
}

export {};
