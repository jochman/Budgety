import type { MeetingStatus } from '@voice-protocol/shared-types';
import { STATUS_LABELS, isProcessing } from '@voice-protocol/shared-types';
import { AlertTriangle, CheckCircle2, CircleDashed, Loader2 } from 'lucide-react';

import { Badge } from '@/components/ui/badge';

export function StatusBadge({ status }: { status: MeetingStatus }) {
  const label = STATUS_LABELS[status] ?? status;

  if (status === 'completed') {
    return (
      <Badge variant="success">
        <CheckCircle2 className="size-3.5" aria-hidden /> {label}
      </Badge>
    );
  }
  if (status === 'failed') {
    return (
      <Badge variant="destructive">
        <AlertTriangle className="size-3.5" aria-hidden /> {label}
      </Badge>
    );
  }
  if (isProcessing(status)) {
    return (
      <Badge variant="warning">
        <Loader2 className="size-3.5 animate-spin" aria-hidden /> {label}
      </Badge>
    );
  }
  return (
    <Badge variant="muted">
      <CircleDashed className="size-3.5" aria-hidden /> {label}
    </Badge>
  );
}
