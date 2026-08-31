/** Timestamp, duration and byte formatting shared across the UI. */

/** `mm:ss`, or `h:mm:ss` past an hour. Used for transcript and player labels. */
export function formatTimestamp(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '--:--';
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  const pad = (value: number) => value.toString().padStart(2, '0');
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(secs)}` : `${pad(minutes)}:${pad(secs)}`;
}

/** Human duration such as `1h 04m` or `18m 42s`. */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '—';
  const total = Math.max(0, Math.round(seconds));
  if (total < 60) return `${total}s`;
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours > 0) return `${hours}h ${minutes.toString().padStart(2, '0')}m`;
  return secs > 0 ? `${minutes}m ${secs.toString().padStart(2, '0')}s` : `${minutes}m`;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (!bytes || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / 1024 ** index;
  return `${value.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

export function formatPercent(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) return '0%';
  return `${Math.round(Math.min(Math.max(ratio, 0), 1) * 100)}%`;
}

export function formatDate(value: string | Date | null | undefined): string {
  if (!value) return '—';
  const date = typeof value === 'string' ? new Date(value) : value;
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date);
}

export function formatDateTime(value: string | Date | null | undefined): string {
  if (!value) return '—';
  const date = typeof value === 'string' ? new Date(value) : value;
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}

const RELATIVE_UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['year', 365 * 24 * 3600],
  ['month', 30 * 24 * 3600],
  ['week', 7 * 24 * 3600],
  ['day', 24 * 3600],
  ['hour', 3600],
  ['minute', 60],
];

export function formatRelative(value: string | Date | null | undefined): string {
  if (!value) return '—';
  const date = typeof value === 'string' ? new Date(value) : value;
  if (Number.isNaN(date.getTime())) return '—';
  const deltaSeconds = (date.getTime() - Date.now()) / 1000;
  const formatter = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' });
  for (const [unit, secondsInUnit] of RELATIVE_UNITS) {
    if (Math.abs(deltaSeconds) >= secondsInUnit) {
      return formatter.format(Math.round(deltaSeconds / secondsInUnit), unit);
    }
  }
  return formatter.format(Math.round(deltaSeconds), 'second');
}

/** Two-letter monogram for generated speaker/user avatars. */
export function initials(name: string): string {
  const cleaned = name.replace(/[^\p{L}\p{N}\s_-]/gu, ' ').trim();
  if (!cleaned) return '?';
  const parts = cleaned.split(/[\s_-]+/).filter(Boolean);
  if (parts.length === 1) {
    return (parts[0] ?? '').slice(0, 2).toUpperCase();
  }
  return `${(parts[0] ?? '')[0] ?? ''}${(parts[1] ?? '')[0] ?? ''}`.toUpperCase();
}

const SPEAKER_COLORS = [
  { bg: 'bg-speaker-0/15', text: 'text-speaker-0', border: 'border-speaker-0/40', dot: 'bg-speaker-0' },
  { bg: 'bg-speaker-1/15', text: 'text-speaker-1', border: 'border-speaker-1/40', dot: 'bg-speaker-1' },
  { bg: 'bg-speaker-2/15', text: 'text-speaker-2', border: 'border-speaker-2/40', dot: 'bg-speaker-2' },
  { bg: 'bg-speaker-3/15', text: 'text-speaker-3', border: 'border-speaker-3/40', dot: 'bg-speaker-3' },
  { bg: 'bg-speaker-4/15', text: 'text-speaker-4', border: 'border-speaker-4/40', dot: 'bg-speaker-4' },
  { bg: 'bg-speaker-5/15', text: 'text-speaker-5', border: 'border-speaker-5/40', dot: 'bg-speaker-5' },
  { bg: 'bg-speaker-6/15', text: 'text-speaker-6', border: 'border-speaker-6/40', dot: 'bg-speaker-6' },
  { bg: 'bg-speaker-7/15', text: 'text-speaker-7', border: 'border-speaker-7/40', dot: 'bg-speaker-7' },
] as const;

export function speakerColor(colorIndex: number | null | undefined) {
  const index = Math.abs(colorIndex ?? 0) % SPEAKER_COLORS.length;
  return SPEAKER_COLORS[index] ?? SPEAKER_COLORS[0];
}
