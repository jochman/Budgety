import { redirect } from 'next/navigation';

import { TopNav } from '@/components/layout/top-nav';
import { auth } from '@/auth';

export async function AppShell({ children }: { children: React.ReactNode }) {
  const session = await auth();
  if (!session?.user?.id) {
    redirect('/signin');
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <TopNav
        user={{
          name: session.user.name,
          email: session.user.email,
          image: session.user.image,
        }}
        workspaces={session.workspaces ?? []}
      />
      <main className="flex-1">{children}</main>
    </div>
  );
}
