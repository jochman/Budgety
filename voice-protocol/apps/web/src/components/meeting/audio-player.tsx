'use client';

import { useQuery } from '@tanstack/react-query';
import { Pause, Play, RotateCcw, RotateCw, Volume2 } from 'lucide-react';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import { useApi } from '@/hooks/use-api';
import { formatTimestamp } from '@/lib/format';
import { queryKeys } from '@/lib/query-keys';
import { usePlayerStore } from '@/stores/player';
import { cn } from '@/lib/utils';

const SPEEDS = [1, 1.25, 1.5, 2] as const;

/**
 * The meeting's single audio element.
 *
 * The URL is a short-lived signed link fetched on demand; recordings are never
 * public and the browser never receives a permanent object URL.
 */
export function AudioPlayer({ meetingId, hasRecording }: { meetingId: string; hasRecording: boolean }) {
  const api = useApi();
  const audioRef = React.useRef<HTMLAudioElement | null>(null);
  const [speed, setSpeed] = React.useState<number>(1);
  const [volume, setVolume] = React.useState(1);

  const { currentTime, duration, playing, seekRequest } = usePlayerStore();
  const { setCurrentTime, setDuration, setPlaying, setAvailable, consumeSeek } = usePlayerStore();

  const mediaQuery = useQuery({
    queryKey: queryKeys.media(meetingId),
    queryFn: () => api.mediaUrl(meetingId),
    enabled: hasRecording,
    // Signed URLs expire; refresh a little before the server-side TTL.
    staleTime: 4 * 60_000,
    refetchInterval: 8 * 60_000,
  });

  const src = mediaQuery.data?.url ?? null;

  React.useEffect(() => {
    setAvailable(Boolean(src));
    return () => setAvailable(false);
  }, [setAvailable, src]);

  React.useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !seekRequest) return;
    if (!src) return;

    audio.currentTime = seekRequest.seconds;
    setCurrentTime(seekRequest.seconds);
    if (seekRequest.play) {
      void audio.play().catch(() => undefined);
    }
    consumeSeek();
  }, [consumeSeek, seekRequest, setCurrentTime, src]);

  React.useEffect(() => {
    if (audioRef.current) audioRef.current.playbackRate = speed;
  }, [speed, src]);

  const toggle = () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (audio.paused) {
      void audio.play().catch(() => undefined);
    } else {
      audio.pause();
    }
  };

  const nudge = (delta: number) => {
    const audio = audioRef.current;
    if (!audio) return;
    audio.currentTime = Math.max(0, Math.min(audio.currentTime + delta, audio.duration || 0));
  };

  if (!hasRecording) {
    return (
      <div className="border-t border-border bg-card px-4 py-3 text-center text-xs text-muted-foreground">
        The recording for this meeting has been deleted. Transcript and analysis are still
        available.
      </div>
    );
  }

  const ratio = duration > 0 ? currentTime / duration : 0;

  return (
    <div className="border-t border-border bg-card/95 px-3 py-2.5 backdrop-blur sm:px-4">
      {src ? (
        // eslint-disable-next-line jsx-a11y/media-has-caption
        <audio
          ref={audioRef}
          src={src}
          preload="metadata"
          data-testid="meeting-audio"
          onLoadedMetadata={(event) => setDuration(event.currentTarget.duration || 0)}
          onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
        />
      ) : null}

      <div className="flex items-center gap-2.5">
        <Button
          size="icon"
          variant="default"
          onClick={toggle}
          disabled={!src}
          aria-label={playing ? 'Pause recording' : 'Play recording'}
        >
          {playing ? <Pause /> : <Play />}
        </Button>

        <Button
          size="icon-sm"
          variant="ghost"
          onClick={() => nudge(-15)}
          disabled={!src}
          aria-label="Back 15 seconds"
        >
          <RotateCcw />
        </Button>
        <Button
          size="icon-sm"
          variant="ghost"
          onClick={() => nudge(15)}
          disabled={!src}
          aria-label="Forward 15 seconds"
        >
          <RotateCw />
        </Button>

        <span className="tabular w-[4.5rem] shrink-0 text-xs text-muted-foreground">
          {formatTimestamp(currentTime)}
        </span>

        <input
          type="range"
          min={0}
          max={Math.max(duration, 0.1)}
          step={0.5}
          value={currentTime}
          disabled={!src}
          aria-label="Seek within the recording"
          onChange={(event) => {
            const next = Number(event.target.value);
            if (audioRef.current) audioRef.current.currentTime = next;
            setCurrentTime(next);
          }}
          className={cn(
            'h-1.5 w-full cursor-pointer appearance-none rounded-full bg-secondary',
            '[&::-webkit-slider-thumb]:size-3 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-primary',
            '[&::-moz-range-thumb]:size-3 [&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:bg-primary',
          )}
          style={{
            backgroundImage: `linear-gradient(to right, hsl(var(--primary)) ${ratio * 100}%, transparent ${ratio * 100}%)`,
          }}
        />

        <span className="tabular w-[4.5rem] shrink-0 text-right text-xs text-muted-foreground">
          {formatTimestamp(duration)}
        </span>

        <Button
          size="sm"
          variant="ghost"
          className="tabular hidden w-14 sm:inline-flex"
          disabled={!src}
          onClick={() => {
            const index = SPEEDS.indexOf(speed as (typeof SPEEDS)[number]);
            setSpeed(SPEEDS[(index + 1) % SPEEDS.length] ?? 1);
          }}
          aria-label="Change playback speed"
        >
          {speed}×
        </Button>

        <div className="hidden items-center gap-1.5 md:flex">
          <Volume2 className="size-4 text-muted-foreground" aria-hidden />
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={volume}
            aria-label="Volume"
            onChange={(event) => {
              const next = Number(event.target.value);
              setVolume(next);
              if (audioRef.current) audioRef.current.volume = next;
            }}
            className="h-1.5 w-20 cursor-pointer appearance-none rounded-full bg-secondary [&::-webkit-slider-thumb]:size-3 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-muted-foreground"
          />
        </div>
      </div>
    </div>
  );
}
