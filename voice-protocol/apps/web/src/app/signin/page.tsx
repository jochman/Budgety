import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { auth } from '@/auth';
import { SignInForm } from '@/components/auth/sign-in-form';
import { Logo } from '@/components/layout/logo';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { serverEnv } from '@/lib/env';

export const metadata: Metadata = { title: 'Sign in' };

export default async function SignInPage({
  searchParams,
}: {
  searchParams: Promise<{ callbackUrl?: string; error?: string }>;
}) {
  const session = await auth();
  const params = await searchParams;

  // Only allow same-origin redirects back into the app.
  const callbackUrl =
    params.callbackUrl && params.callbackUrl.startsWith('/') && !params.callbackUrl.startsWith('//')
      ? params.callbackUrl
      : '/meetings';

  if (session?.user?.id) {
    redirect(callbackUrl);
  }

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-6 px-4 py-12">
      <Logo />
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle className="text-xl">Sign in to Voice Protocol</CardTitle>
          <CardDescription>
            Meeting recordings become speaker-attributed transcripts, minutes and action items.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <SignInForm
            callbackUrl={callbackUrl}
            googleEnabled={serverEnv.googleEnabled}
            initialError={params.error ?? null}
          />
        </CardContent>
      </Card>
      <p className="max-w-md text-center text-xs text-muted-foreground">
        Recordings and transcripts stay inside your workspace. Audio is stored in your own object
        storage and can be deleted at any time.
      </p>
    </div>
  );
}
