import type { Metadata } from 'next';
import { notFound } from 'next/navigation';

import { AppShell } from '@/components/layout/app-shell';
import { MeetingWorkspace } from '@/components/meeting/meeting-workspace';
import { getServerApiClient } from '@/lib/server-api';

interface PageProps {
  params: Promise<{ meetingId: string }>;
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { meetingId } = await params;
  const client = await getServerApiClient();
  if (!client) return { title: 'Meeting' };
  try {
    const meeting = await client.getMeeting(meetingId);
    return { title: meeting.title };
  } catch {
    return { title: 'Meeting' };
  }
}

export default async function MeetingPage({ params }: PageProps) {
  const { meetingId } = await params;

  // Fail fast on a deleted meeting or one in another workspace, rather than
  // letting the client render a shell that will only error afterwards.
  const client = await getServerApiClient();
  if (client) {
    try {
      await client.getMeeting(meetingId);
    } catch {
      notFound();
    }
  }

  return (
    <AppShell>
      <MeetingWorkspace meetingId={meetingId} />
    </AppShell>
  );
}
