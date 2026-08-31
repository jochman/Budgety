import Link from 'next/link';

import { Button } from '@/components/ui/button';

export default function NotFound() {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-4 px-4 text-center">
      <p className="text-sm font-medium text-muted-foreground">404</p>
      <h1 className="text-2xl font-semibold tracking-tight">We could not find that meeting</h1>
      <p className="max-w-md text-sm text-muted-foreground">
        It may have been deleted, or it belongs to a workspace you are not a member of.
      </p>
      <Button asChild>
        <Link href="/meetings">Back to meetings</Link>
      </Button>
    </div>
  );
}
