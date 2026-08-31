'use client';

import type { ActionItem, ActionItemStatus, Speaker } from '@voice-protocol/shared-types';
import { ACTION_ITEM_STATUSES, ACTION_ITEM_STATUS_LABELS } from '@voice-protocol/shared-types';
import { ListChecks, Plus, Trash2 } from 'lucide-react';
import * as React from 'react';
import { toast } from 'sonner';

import { TimestampButton } from '@/components/meeting/timestamp-button';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import {
  useCreateActionItem,
  useDeleteActionItem,
  useUpdateActionItem,
} from '@/hooks/use-analysis';

const UNASSIGNED = '__unassigned__';

const STATUS_VARIANT: Record<ActionItemStatus, 'muted' | 'warning' | 'success' | 'secondary'> = {
  open: 'muted',
  in_progress: 'warning',
  done: 'success',
  cancelled: 'secondary',
};

function OwnerCell({
  item,
  speakers,
  onChange,
}: {
  item: ActionItem;
  speakers: Speaker[];
  onChange: (speakerId: string | null) => void;
}) {
  if (speakers.length === 0) {
    return <span className="text-sm">{item.owner_name ?? '—'}</span>;
  }
  return (
    <Select
      value={item.owner_speaker_id ?? UNASSIGNED}
      onValueChange={(value) => onChange(value === UNASSIGNED ? null : value)}
    >
      <SelectTrigger className="h-8 w-40 text-xs" aria-label="Action item owner">
        <SelectValue placeholder={item.owner_name ?? 'Unassigned'} />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={UNASSIGNED}>{item.owner_text ?? 'Unassigned'}</SelectItem>
        {speakers.map((speaker) => (
          <SelectItem key={speaker.id} value={speaker.id}>
            {speaker.resolved_name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function DescriptionCell({
  item,
  onSave,
}: {
  item: ActionItem;
  onSave: (description: string) => void;
}) {
  const [draft, setDraft] = React.useState(item.description);
  React.useEffect(() => setDraft(item.description), [item.description]);

  return (
    <div className="space-y-1">
      <Input
        value={draft}
        aria-label="Action item description"
        onChange={(event) => setDraft(event.target.value)}
        onBlur={() => {
          const next = draft.trim();
          if (next && next !== item.description) onSave(next);
        }}
        className="h-8 border-transparent bg-transparent px-1.5 text-sm shadow-none hover:border-input focus-visible:border-input"
      />
      {!item.is_explicit ? (
        <Badge variant="outline" className="text-[10px]">
          inferred, not stated verbatim
        </Badge>
      ) : null}
    </div>
  );
}

export function ActionItemsSection({
  meetingId,
  items,
  speakers,
}: {
  meetingId: string;
  items: ActionItem[];
  speakers: Speaker[];
}) {
  const create = useCreateActionItem(meetingId);
  const update = useUpdateActionItem(meetingId);
  const remove = useDeleteActionItem(meetingId);

  const patch = (itemId: string, input: Parameters<typeof update.mutate>[0]) => {
    update.mutate({ ...input, itemId }, { onError: () => toast.error('Could not save the change') });
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">
          Edits you make here are kept when the analysis is regenerated.
        </p>
        <Button
          size="sm"
          variant="outline"
          onClick={() =>
            create.mutate(
              { description: 'New action item', status: 'open' },
              { onError: () => toast.error('Could not add the action item') },
            )
          }
          loading={create.isPending}
        >
          <Plus /> Add action item
        </Button>
      </div>

      {items.length === 0 ? (
        <EmptyState
          icon={ListChecks}
          title="No action items"
          description="The model found nothing that was clearly assigned. Add one manually if you disagree."
        />
      ) : (
        <div className="rounded-lg border border-border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-44">Owner</TableHead>
                <TableHead>Action</TableHead>
                <TableHead className="w-36">Due</TableHead>
                <TableHead className="w-24">Source</TableHead>
                <TableHead className="w-36">Status</TableHead>
                <TableHead className="w-12" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((item) => (
                <TableRow key={item.id} data-testid="action-item-row">
                  <TableCell>
                    <OwnerCell
                      item={item}
                      speakers={speakers}
                      onChange={(speakerId) =>
                        patch(item.id, { owner_speaker_id: speakerId, itemId: item.id })
                      }
                    />
                  </TableCell>

                  <TableCell>
                    <DescriptionCell
                      item={item}
                      onSave={(description) => patch(item.id, { description, itemId: item.id })}
                    />
                  </TableCell>

                  <TableCell>
                    <Input
                      type="date"
                      defaultValue={item.due_date ?? ''}
                      aria-label="Due date"
                      onChange={(event) =>
                        patch(item.id, { due_date: event.target.value || null, itemId: item.id })
                      }
                      className="h-8 text-xs"
                    />
                    {item.due_date_text && !item.due_date ? (
                      <span className="text-[11px] text-muted-foreground">
                        said “{item.due_date_text}”
                      </span>
                    ) : null}
                  </TableCell>

                  <TableCell>
                    <TimestampButton seconds={item.timestamp_seconds} />
                  </TableCell>

                  <TableCell>
                    <Select
                      value={item.status}
                      onValueChange={(value) =>
                        patch(item.id, { status: value as ActionItemStatus, itemId: item.id })
                      }
                    >
                      <SelectTrigger className="h-8 w-32 text-xs" aria-label="Action item status">
                        <SelectValue>
                          <Badge variant={STATUS_VARIANT[item.status]}>
                            {ACTION_ITEM_STATUS_LABELS[item.status]}
                          </Badge>
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent>
                        {ACTION_ITEM_STATUSES.map((status) => (
                          <SelectItem key={status} value={status}>
                            {ACTION_ITEM_STATUS_LABELS[status]}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </TableCell>

                  <TableCell>
                    <Button
                      size="icon-sm"
                      variant="ghost"
                      aria-label="Delete action item"
                      onClick={() => remove.mutate(item.id)}
                    >
                      <Trash2 className="text-muted-foreground" />
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
