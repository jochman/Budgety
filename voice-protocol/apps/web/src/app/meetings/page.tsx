import type { Metadata } from 'next';

import { auth } from '@/auth';
import { AppShell } from '@/components/layout/app-shell';
import { MeetingList } from '@/components/dashboard/meeting-list';
import { NewMeetingPanel } from '@/components/dashboard/new-meeting-panel';

export const metadata: Metadata = { title: 'Meetings' };

export default async function MeetingsPage() {
  const session = await auth();
  const workspaceId = session?.workspaces?.[0]?.id;

  return (
    <AppShell>
      <div className="mx-auto w-full max-w-6xl space-y-8 px-4 py-8 sm:px-6">
        <header className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">New meeting</h1>
          <p className="text-sm text-muted-foreground">
            Upload a recording or record in the browser. Processing runs on the server, so you can
            close this tab and come back later.
          </p>
        </header>

        <NewMeetingPanel workspaceId={workspaceId} />
        <MeetingList workspaceId={workspaceId} />
      </div>
    </AppShell>
  );
}
