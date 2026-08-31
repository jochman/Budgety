'use client';

import * as React from 'react';

import { Button } from '@/components/ui/button';

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  React.useEffect(() => {
    // The message is intentionally not rendered: it can contain internals.
    console.error(error);
  }, [error]);

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-4 px-4 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">Something went wrong</h1>
      <p className="max-w-md text-sm text-muted-foreground">
        The page could not be rendered. Try again — if it keeps happening, quote this reference:{' '}
        <span className="font-mono text-xs">{error.digest ?? 'unknown'}</span>
      </p>
      <Button onClick={reset}>Try again</Button>
    </div>
  );
}
