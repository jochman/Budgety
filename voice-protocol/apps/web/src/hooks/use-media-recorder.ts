'use client';

import * as React from 'react';

export type RecorderState = 'idle' | 'requesting' | 'recording' | 'paused' | 'stopped' | 'error';

export interface RecorderResult {
  blob: Blob;
  mimeType: string;
  extension: string;
  durationSeconds: number;
}

/** Preference order: Opus in WebM is small and universally decodable by FFmpeg. */
const CANDIDATE_TYPES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/ogg;codecs=opus',
  'audio/mp4',
];

const EXTENSIONS: Record<string, string> = {
  'audio/webm': 'webm',
  'audio/ogg': 'oga',
  'audio/mp4': 'm4a',
};

export function pickMimeType(): string {
  if (typeof MediaRecorder === 'undefined') return '';
  return CANDIDATE_TYPES.find((type) => MediaRecorder.isTypeSupported(type)) ?? '';
}

export function extensionFor(mimeType: string): string {
  const base = mimeType.split(';')[0]?.trim() ?? '';
  return EXTENSIONS[base] ?? 'webm';
}

/**
 * Browser recording built on MediaRecorder.
 *
 * Chunks are collected on a one-second timeslice so a crashed tab loses at most
 * a second, and the recorder keeps running while the page is hidden.
 */
export function useMediaRecorder() {
  const [state, setState] = React.useState<RecorderState>('idle');
  const [elapsedSeconds, setElapsed] = React.useState(0);
  const [level, setLevel] = React.useState(0);
  const [error, setError] = React.useState<string | null>(null);
  const [devices, setDevices] = React.useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = React.useState<string | undefined>(undefined);

  const recorderRef = React.useRef<MediaRecorder | null>(null);
  const streamRef = React.useRef<MediaStream | null>(null);
  const chunksRef = React.useRef<Blob[]>([]);
  const audioContextRef = React.useRef<AudioContext | null>(null);
  const rafRef = React.useRef<number | null>(null);
  const tickRef = React.useRef<ReturnType<typeof setInterval> | null>(null);

  const active = state === 'recording' || state === 'paused';

  const teardown = React.useCallback(() => {
    if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    rafRef.current = null;
    if (tickRef.current) clearInterval(tickRef.current);
    tickRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    void audioContextRef.current?.close().catch(() => undefined);
    audioContextRef.current = null;
    setLevel(0);
  }, []);

  React.useEffect(() => teardown, [teardown]);

  // Guard against losing a recording to an accidental tab close.
  React.useEffect(() => {
    if (!active) return undefined;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [active]);

  const refreshDevices = React.useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    const all = await navigator.mediaDevices.enumerateDevices();
    setDevices(all.filter((device) => device.kind === 'audioinput'));
  }, []);

  const monitorLevel = React.useCallback((stream: MediaStream) => {
    const AudioCtx =
      window.AudioContext ??
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;

    const context = new AudioCtx();
    audioContextRef.current = context;
    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    context.createMediaStreamSource(stream).connect(analyser);
    const buffer = new Uint8Array(analyser.frequencyBinCount);

    const sample = () => {
      analyser.getByteTimeDomainData(buffer);
      let sum = 0;
      for (const value of buffer) {
        const centred = (value - 128) / 128;
        sum += centred * centred;
      }
      setLevel(Math.min(1, Math.sqrt(sum / buffer.length) * 3));
      rafRef.current = requestAnimationFrame(sample);
    };
    rafRef.current = requestAnimationFrame(sample);
  }, []);

  const start = React.useCallback(async () => {
    setError(null);
    setState('requesting');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          deviceId: deviceId ? { exact: deviceId } : undefined,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      streamRef.current = stream;
      await refreshDevices();

      const mimeType = pickMimeType();
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      chunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.start(1000);
      recorderRef.current = recorder;

      monitorLevel(stream);
      setElapsed(0);
      tickRef.current = setInterval(() => setElapsed((value) => value + 1), 1000);
      setState('recording');
    } catch (cause) {
      teardown();
      setState('error');
      setError(
        cause instanceof DOMException && cause.name === 'NotAllowedError'
          ? 'Microphone access was denied. Allow it in your browser settings and try again.'
          : 'No microphone is available.',
      );
    }
  }, [deviceId, monitorLevel, refreshDevices, teardown]);

  const pause = React.useCallback(() => {
    if (recorderRef.current?.state !== 'recording') return;
    recorderRef.current.pause();
    if (tickRef.current) clearInterval(tickRef.current);
    tickRef.current = null;
    setState('paused');
  }, []);

  const resume = React.useCallback(() => {
    if (recorderRef.current?.state !== 'paused') return;
    recorderRef.current.resume();
    tickRef.current = setInterval(() => setElapsed((value) => value + 1), 1000);
    setState('recording');
  }, []);

  const stop = React.useCallback((): Promise<RecorderResult | null> => {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state === 'inactive') return Promise.resolve(null);

    return new Promise((resolve) => {
      recorder.onstop = () => {
        const mimeType = recorder.mimeType || 'audio/webm';
        const blob = new Blob(chunksRef.current, { type: mimeType });
        chunksRef.current = [];
        recorderRef.current = null;
        teardown();
        setState('stopped');
        resolve({
          blob,
          mimeType,
          extension: extensionFor(mimeType),
          durationSeconds: elapsedSeconds,
        });
      };
      recorder.stop();
    });
  }, [elapsedSeconds, teardown]);

  const reset = React.useCallback(() => {
    chunksRef.current = [];
    recorderRef.current = null;
    teardown();
    setElapsed(0);
    setError(null);
    setState('idle');
  }, [teardown]);

  return {
    state,
    active,
    elapsedSeconds,
    level,
    error,
    devices,
    deviceId,
    setDeviceId,
    refreshDevices,
    start,
    pause,
    resume,
    stop,
    reset,
  };
}
