import {
  ArrowRight,
  AudioLines,
  ClipboardCheck,
  ListChecks,
  Server,
  ShieldCheck,
  Users,
} from 'lucide-react';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { auth } from '@/auth';
import { Logo } from '@/components/layout/logo';
import { ThemeToggle } from '@/components/layout/theme-toggle';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const PIPELINE = [
  'Object storage',
  'FFmpeg',
  'Transcription',
  'Diarization',
  'Alignment',
  'LLM analysis',
];

const FEATURES = [
  {
    icon: AudioLines,
    title: 'Speaker-attributed transcripts',
    body: 'faster-whisper and pyannote.audio run as independent workers, then overlap-based alignment stitches words to the speaker who actually said them.',
  },
  {
    icon: Users,
    title: 'Name speakers after the fact',
    body: 'Listen to an automatically chosen voice sample, type a real name, and regenerate only the derived outputs. Transcription is never repeated.',
  },
  {
    icon: ClipboardCheck,
    title: 'Evidence-linked minutes',
    body: 'Every decision, risk and action item carries the transcript segments it came from, so one click seeks the audio to the exact moment.',
  },
  {
    icon: ListChecks,
    title: 'Action items you can work with',
    body: 'Owners, due dates and status live in a real table. Manual edits survive re-analysis.',
  },
  {
    icon: Server,
    title: 'Scales the boring way',
    body: 'Stateless API and web containers, Celery queues per stage, and GPU workers that scale independently of the web tier.',
  },
  {
    icon: ShieldCheck,
    title: 'Runs fully offline',
    body: 'PostgreSQL, MinIO, local Whisper and pyannote, and any OpenAI-compatible LLM endpoint. No recording ever has to leave your network.',
  },
];

export default async function LandingPage() {
  const session = await auth();
  if (session?.user?.id) {
    redirect('/meetings');
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex h-14 items-center gap-4 border-b border-border px-4 sm:px-6">
        <Logo />
        <div className="ml-auto flex items-center gap-2">
          <ThemeToggle />
          <Button asChild size="sm">
            <Link href="/signin">Sign in</Link>
          </Button>
        </div>
      </header>

      <main className="flex-1">
        <section className="mx-auto max-w-5xl px-4 py-16 text-center sm:px-6 sm:py-24">
          <Badge variant="secondary" className="mb-5">
            Self-hostable meeting intelligence
          </Badge>
          <h1 className="text-balance text-4xl font-semibold tracking-tight sm:text-5xl">
            Meeting recordings in. Minutes you can defend out.
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-pretty text-base text-muted-foreground sm:text-lg">
            Voice Protocol transcribes long meetings, separates who spoke when, and produces a
            protocol, decisions, risks, open questions and action items — every one of them linked
            back to the second of audio it came from.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Button asChild size="lg">
              <Link href="/signin">
                Start a meeting <ArrowRight />
              </Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <a href="https://github.com" target="_blank" rel="noreferrer noopener">
                Read the architecture
              </a>
            </Button>
          </div>

          <div className="mt-12 flex flex-wrap items-center justify-center gap-x-2 gap-y-3 text-xs text-muted-foreground">
            {PIPELINE.map((step, index) => (
              <span key={step} className="flex items-center gap-2">
                <span className="rounded-full border border-border bg-card px-3 py-1 font-medium">
                  {step}
                </span>
                {index < PIPELINE.length - 1 ? <span aria-hidden>→</span> : null}
              </span>
            ))}
          </div>
        </section>

        <section className="border-t border-border bg-card/40">
          <div className="mx-auto grid max-w-6xl gap-4 px-4 py-16 sm:grid-cols-2 sm:px-6 lg:grid-cols-3">
            {FEATURES.map(({ icon: Icon, title, body }) => (
              <Card key={title} className="bg-background">
                <CardHeader className="pb-3">
                  <div className="mb-2 flex size-9 items-center justify-center rounded-md bg-primary/10 text-primary">
                    <Icon className="size-4.5" aria-hidden />
                  </div>
                  <CardTitle>{title}</CardTitle>
                </CardHeader>
                <CardContent className="text-sm leading-relaxed text-muted-foreground">
                  {body}
                </CardContent>
              </Card>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-border px-4 py-6 text-center text-xs text-muted-foreground sm:px-6">
        Voice Protocol — audio, transcripts and analysis stay in infrastructure you control.
      </footer>
    </div>
  );
}
