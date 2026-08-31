import type { Metadata } from 'next';

import { AppShell } from '@/components/layout/app-shell';
import { WorkspaceSettingsForm } from '@/components/settings/workspace-settings-form';

export const metadata: Metadata = { title: 'Workspace settings' };

export default async function WorkspaceSettingsPage({
  params,
}: {
  params: Promise<{ workspaceId: string }>;
}) {
  const { workspaceId } = await params;

  return (
    <AppShell>
      <div className="mx-auto w-full max-w-3xl space-y-6 px-4 py-8 sm:px-6">
        <header className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">Workspace settings</h1>
          <p className="text-sm text-muted-foreground">
            Retention and defaults for every meeting in this workspace.
          </p>
        </header>
        <WorkspaceSettingsForm workspaceId={workspaceId} />
      </div>
    </AppShell>
  );
}
