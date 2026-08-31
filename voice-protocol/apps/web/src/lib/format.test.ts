import { describe, expect, it } from 'vitest';

import {
  formatBytes,
  formatDuration,
  formatPercent,
  formatTimestamp,
  initials,
  speakerColor,
} from '@/lib/format';

describe('formatTimestamp', () => {
  it('uses mm:ss below an hour and h:mm:ss above it', () => {
    expect(formatTimestamp(0)).toBe('00:00');
    expect(formatTimestamp(134)).toBe('02:14');
    expect(formatTimestamp(1421.3)).toBe('23:41');
    expect(formatTimestamp(3725)).toBe('1:02:05');
  });

  it('renders a placeholder rather than NaN for missing values', () => {
    expect(formatTimestamp(null)).toBe('--:--');
    expect(formatTimestamp(undefined)).toBe('--:--');
    expect(formatTimestamp(Number.NaN)).toBe('--:--');
  });
});

describe('formatDuration', () => {
  it('scales the unit to the magnitude', () => {
    expect(formatDuration(42)).toBe('42s');
    expect(formatDuration(1122)).toBe('18m 42s');
    expect(formatDuration(1200)).toBe('20m');
    expect(formatDuration(3840)).toBe('1h 04m');
  });

  it('returns a dash when the duration is unknown', () => {
    expect(formatDuration(null)).toBe('—');
  });
});

describe('formatBytes and formatPercent', () => {
  it('formats byte counts', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1536)).toBe('1.5 KB');
    expect(formatBytes(5 * 1024 ** 3)).toBe('5.0 GB');
  });

  it('clamps ratios into 0-100%', () => {
    expect(formatPercent(0)).toBe('0%');
    expect(formatPercent(0.634)).toBe('63%');
    expect(formatPercent(1.4)).toBe('100%');
    expect(formatPercent(null)).toBe('0%');
  });
});

describe('initials', () => {
  it('builds a monogram from a display name', () => {
    expect(initials('Alex Johnson')).toBe('AJ');
    expect(initials('Sarah')).toBe('SA');
    expect(initials('SPEAKER_00')).toBe('S0');
  });

  it('never throws on empty or symbol-only input', () => {
    expect(initials('')).toBe('?');
    expect(initials('  ***  ')).toBe('?');
  });
});

describe('speakerColor', () => {
  it('is deterministic and wraps around the palette', () => {
    expect(speakerColor(0)).toBe(speakerColor(8));
    expect(speakerColor(1)).not.toBe(speakerColor(0));
    expect(speakerColor(null)).toBe(speakerColor(0));
  });
});
