'use client';

import type {
  ProtocolTemplateKey,
  RetentionPolicy,
  WorkspaceSettings,
} from '@voice-protocol/shared-types';
import { PROTOCOL_TEMPLATES, TEMPLATE_LABELS } from '@voice-protocol/shared-types';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as React from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { useApi } from '@/hooks/use-api';
import { queryKeys } from '@/lib/query-keys';

const RETENTION_LABELS: Record<RetentionPolicy, string> = {
  keep_forever: 'Keep recordings indefinitely',
  delete_recording_after_days: 'Delete the source audio after N days, keep transcript and analysis',
  delete_everything_after_days: 'Delete the meeting and everything in it after N days',
};

export function WorkspaceSettingsForm({ workspaceId }: { workspaceId: string }) {
  const api = useApi();
  const queryClient = useQueryClient();

  const query = useQuery({
    queryKey: queryKeys.workspaceSettings(workspaceId),
    queryFn: () => api.workspaceSettings(workspaceId),
  });

  const [draft, setDraft] = React.useState<WorkspaceSettings | null>(null);
  React.useEffect(() => {
    if (query.data) setDraft(query.data);
  }, [query.data]);

  const save = useMutation({
    mutationFn: (input: Parameters<typeof api.updateWorkspaceSettings>[1]) =>
      api.updateWorkspaceSettings(workspaceId, input),
    onSuccess: (settings) => {
      queryClient.setQueryData(queryKeys.workspaceSettings(workspaceId), settings);
      toast.success('Workspace settings saved');
    },
    onError: () => toast.error('Could not save the settings'),
  });

  if (query.isLoading || !draft) {
    return <Skeleton className="h-72" />;
  }

  const needsDays = draft.retention_policy !== 'keep_forever';

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Workspace</CardTitle>
          <CardDescription>Applies to every meeting in this workspace.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="workspace-name">Name</Label>
            <Input
              id="workspace-name"
              value={draft.name}
              onChange={(event) => setDraft({ ...draft, name: event.target.value })}
              className="max-w-md"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="default-template">Default protocol template</Label>
            <Select
              value={draft.default_template}
              onValueChange={(value) =>
                setDraft({ ...draft, default_template: value as ProtocolTemplateKey })
              }
            >
              <SelectTrigger id="default-template" className="max-w-md">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {PROTOCOL_TEMPLATES.map((key) => (
                  <SelectItem key={key} value={key}>
                    {TEMPLATE_LABELS[key]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Data retention</CardTitle>
          <CardDescription>
            A cleanup worker enforces this policy. Deleted audio is removed from object storage,
            not just hidden.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="retention-policy">Policy</Label>
            <Select
              value={draft.retention_policy}
              onValueChange={(value) =>
                setDraft({ ...draft, retention_policy: value as RetentionPolicy })
              }
            >
              <SelectTrigger id="retention-policy" className="max-w-2xl">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(RETENTION_LABELS) as RetentionPolicy[]).map((policy) => (
                  <SelectItem key={policy} value={policy}>
                    {RETENTION_LABELS[policy]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {needsDays ? (
            <div className="space-y-1.5">
              <Label htmlFor="retention-days">Days to keep</Label>
              <Input
                id="retention-days"
                type="number"
                min={1}
                max={3650}
                value={draft.retention_days ?? 30}
                onChange={(event) =>
                  setDraft({ ...draft, retention_days: Number(event.target.value) })
                }
                className="max-w-32"
              />
            </div>
          ) : null}
        </CardContent>
      </Card>

      <Button
        onClick={() =>
          save.mutate({
            name: draft.name,
            default_template: draft.default_template,
            retention_policy: draft.retention_policy,
            retention_days: needsDays ? (draft.retention_days ?? 30) : null,
          })
        }
        loading={save.isPending}
      >
        Save settings
      </Button>
    </div>
  );
}
