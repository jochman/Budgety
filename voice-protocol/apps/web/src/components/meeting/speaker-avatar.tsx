import { initials, speakerColor } from '@/lib/format';
import { cn } from '@/lib/utils';

/** Monogram avatar coloured deterministically by the speaker's colour index. */
export function SpeakerAvatar({
  name,
  colorIndex,
  className,
}: {
  name: string;
  colorIndex: number;
  className?: string;
}) {
  const colors = speakerColor(colorIndex);
  return (
    <span
      aria-hidden
      className={cn(
        'flex size-8 shrink-0 items-center justify-center rounded-full border text-[11px] font-semibold',
        colors.bg,
        colors.text,
        colors.border,
        className,
      )}
    >
      {initials(name)}
    </span>
  );
}
