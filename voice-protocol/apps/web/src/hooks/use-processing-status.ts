'use client';

import type { ProcessingStatus } from '@voice-protocol/shared-types';
import { isTerminalStatus } from '@voice-protocol/shared-types';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import * as React from 'react';

import { useApi } from '@/hooks/use-api';
import { derivedKeys, queryKeys } from '@/lib/query-keys';

/**
 * Live pipeline progress.
 *
 * Server-Sent Events are the primary transport; a slow poll runs alongside as a
 * safety net for proxies that break long-lived connections. The upload request
 * is never held open for AI work, so a user can close the tab and come back.
 */
export function useProcessingStatus(meetingId: string, enabled = true) {
  const api = useApi();
  const queryClient = useQueryClient();
  const [streaming, setStreaming] = React.useState(false);

  const query = useQuery({
    queryKey: queryKeys.processing(meetingId),
    queryFn: () => api.processingStatus(meetingId),
    enabled,
    // While SSE is connected the poll only guards against a dropped stream.
    refetchInterval(currentQuery) {
      const status = currentQuery.state.data;
      if (!status || isTerminalStatus(status.status)) return false;
      return streaming ? 20_000 : 4_000;
    },
  });

  const status = query.data;
  const finished = status ? isTerminalStatus(status.status) : false;

  React.useEffect(() => {
    if (!enabled || finished || typeof window === 'undefined') return undefined;

    const source = new EventSource(api.processingStreamUrl(meetingId));
    let closed = false;

    const close = () => {
      if (!closed) {
        closed = true;
        source.close();
        setStreaming(false);
      }
    };

    source.onopen = () => setStreaming(true);

    source.addEventListener('status', (event) => {
      try {
        const payload = JSON.parse((event as MessageEvent<string>).data) as ProcessingStatus;
        queryClient.setQueryData(queryKeys.processing(meetingId), payload);
        if (isTerminalStatus(payload.status)) {
          // Analysis has landed: refresh everything derived from it.
          for (const key of derivedKeys(meetingId)) {
            void queryClient.invalidateQueries({ queryKey: key });
          }
        }
      } catch {
        // A malformed frame is not worth tearing the stream down for.
      }
    });

    source.addEventListener('done', () => {
      for (const key of derivedKeys(meetingId)) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
      close();
    });

    source.onerror = () => {
      // Fall back to polling; EventSource retries on its own schedule.
      setStreaming(false);
    };

    return close;
  }, [api, enabled, finished, meetingId, queryClient]);

  return { ...query, streaming, status };
}
