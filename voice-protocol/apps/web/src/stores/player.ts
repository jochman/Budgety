'use client';

import { create } from 'zustand';

/**
 * Shared audio player state.
 *
 * Any timestamp anywhere in the app (a decision, an action item source, a
 * transcript row) can call `seek()` and the single player at the bottom of the
 * meeting workspace jumps there.
 */
interface PlayerState {
  currentTime: number;
  duration: number;
  playing: boolean;
  available: boolean;
  /** Consumed by the player element, then cleared. */
  seekRequest: { seconds: number; play: boolean; nonce: number } | null;

  seek: (seconds: number, options?: { play?: boolean }) => void;
  consumeSeek: () => void;
  setCurrentTime: (seconds: number) => void;
  setDuration: (seconds: number) => void;
  setPlaying: (playing: boolean) => void;
  setAvailable: (available: boolean) => void;
  reset: () => void;
}

export const usePlayerStore = create<PlayerState>((set) => ({
  currentTime: 0,
  duration: 0,
  playing: false,
  available: false,
  seekRequest: null,

  seek: (seconds, options) =>
    set((state) => ({
      seekRequest: {
        seconds: Math.max(0, seconds),
        play: options?.play ?? true,
        // The nonce makes repeated seeks to the same timestamp observable.
        nonce: (state.seekRequest?.nonce ?? 0) + 1,
      },
    })),
  consumeSeek: () => set({ seekRequest: null }),
  setCurrentTime: (currentTime) => set({ currentTime }),
  setDuration: (duration) => set({ duration }),
  setPlaying: (playing) => set({ playing }),
  setAvailable: (available) => set({ available }),
  reset: () =>
    set({ currentTime: 0, duration: 0, playing: false, available: false, seekRequest: null }),
}));

/** Convenience selector for components that only need to jump to a timestamp. */
export function useSeek() {
  return usePlayerStore((state) => state.seek);
}
