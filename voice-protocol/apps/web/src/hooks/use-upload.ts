'use client';

import { ApiError, type UploadProgress } from '@voice-protocol/api-client';
import type { Meeting } from '@voice-protocol/shared-types';
import { useQueryClient } from '@tanstack/react-query';
import * as React from 'react';

import { useApi } from '@/hooks/use-api';
import { queryKeys } from '@/lib/query-keys';

export interface UploadState {
  status: 'idle' | 'uploading' | 'finalising' | 'done' | 'error';
  progress: UploadProgress | null;
  error: string | null;
}

const INITIAL: UploadState = { status: 'idle', progress: null, error: null };

/**
 * Uploads straight to object storage using a presigned URL (multipart for large
 * files), then calls `upload-complete` which validates the object and queues
 * the pipeline. Nothing large passes through the API or the Next.js server.
 */
export function useRecordingUpload() {
  const api = useApi();
  const queryClient = useQueryClient();
  const [state, setState] = React.useState<UploadState>(INITIAL);
  const abortRef = React.useRef<AbortController | null>(null);

  const reset = React.useCallback(() => {
    abortRef.current = null;
    setState(INITIAL);
  }, []);

  const cancel = React.useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setState({ status: 'idle', progress: null, error: null });
  }, []);

  const upload = React.useCallback(
    async (meetingId: string, file: Blob, filename: string): Promise<Meeting | null> => {
      const controller = new AbortController();
      abortRef.current = controller;
      setState({ status: 'uploading', progress: null, error: null });

      try {
        const meeting = await api.uploadRecording(meetingId, file, filename, {
          signal: controller.signal,
          onProgress: (progress) => {
            setState((previous) => ({
              ...previous,
              status: progress.ratio >= 1 ? 'finalising' : 'uploading',
              progress,
            }));
          },
        });
        queryClient.setQueryData(queryKeys.meeting(meetingId), meeting);
        void queryClient.invalidateQueries({ queryKey: ['meetings'] });
        setState((previous) => ({ ...previous, status: 'done' }));
        return meeting;
      } catch (error) {
        if (error instanceof ApiError && error.code === 'UPLOAD_ABORTED') {
          setState(INITIAL);
          return null;
        }
        setState({
          status: 'error',
          progress: null,
          error:
            error instanceof ApiError
              ? error.message
              : 'The upload failed. Check your connection and try again.',
        });
        return null;
      } finally {
        abortRef.current = null;
      }
    },
    [api, queryClient],
  );

  return { ...state, upload, cancel, reset };
}
