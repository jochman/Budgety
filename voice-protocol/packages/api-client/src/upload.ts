import type {
  CompletedPart,
  Meeting,
  PresignResponse,
} from '@voice-protocol/shared-types';

import { ApiError } from './errors';

export interface UploadProgress {
  /** Bytes confirmed as written to object storage. */
  loaded: number;
  total: number;
  /** 0..1 */
  ratio: number;
  partsCompleted: number;
  partsTotal: number;
}

export interface UploadHandlers {
  onProgress?: (progress: UploadProgress) => void;
  signal?: AbortSignal;
}

export interface UploadTarget {
  presign: (input: {
    meeting_id: string;
    filename: string;
    content_type: string | null;
    size_bytes: number;
  }) => Promise<PresignResponse>;
  complete: (
    meetingId: string,
    input: {
      object_key: string;
      upload_id?: string | null;
      parts?: CompletedPart[];
      filename?: string | null;
      content_type?: string | null;
      start_processing?: boolean;
    },
  ) => Promise<Meeting>;
  abort?: (input: { object_key: string; upload_id: string }) => Promise<unknown>;
}

/**
 * PUT one blob straight to object storage with progress reporting.
 *
 * `XMLHttpRequest` is used rather than `fetch` because upload progress events
 * are not available on request bodies in browsers yet.
 */
export function putToStorage(
  url: string,
  body: Blob,
  headers: Record<string, string>,
  handlers: { onProgress?: (loaded: number) => void; signal?: AbortSignal } = {},
): Promise<{ etag: string | null }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', url, true);
    for (const [key, value] of Object.entries(headers)) {
      xhr.setRequestHeader(key, value);
    }

    const abort = () => xhr.abort();
    handlers.signal?.addEventListener('abort', abort, { once: true });

    const cleanup = () => handlers.signal?.removeEventListener('abort', abort);

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) handlers.onProgress?.(event.loaded);
    };
    xhr.onload = () => {
      cleanup();
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve({ etag: xhr.getResponseHeader('etag') });
      } else {
        reject(
          new ApiError(xhr.status, {
            code: 'UPLOAD_FAILED',
            message: `Object storage rejected the upload (HTTP ${xhr.status}).`,
          }),
        );
      }
    };
    xhr.onerror = () => {
      cleanup();
      reject(
        new ApiError(0, {
          code: 'UPLOAD_NETWORK_ERROR',
          message: 'The upload connection was interrupted.',
        }),
      );
    };
    xhr.onabort = () => {
      cleanup();
      reject(
        new ApiError(0, { code: 'UPLOAD_ABORTED', message: 'The upload was cancelled.' }),
      );
    };
    xhr.send(body);
  });
}

/**
 * Upload a recording directly to object storage, then tell the API about it.
 *
 * Nothing large ever passes through the API process: it only signs URLs and
 * validates the finished object.
 */
export async function uploadRecording(
  target: UploadTarget,
  meetingId: string,
  file: Blob,
  filename: string,
  handlers: UploadHandlers = {},
): Promise<Meeting> {
  const contentType = file.type || 'application/octet-stream';
  const presigned = await target.presign({
    meeting_id: meetingId,
    filename,
    content_type: contentType,
    size_bytes: file.size,
  });

  const report = (loaded: number, partsCompleted: number, partsTotal: number) => {
    handlers.onProgress?.({
      loaded: Math.min(loaded, file.size),
      total: file.size,
      ratio: file.size > 0 ? Math.min(loaded / file.size, 1) : 1,
      partsCompleted,
      partsTotal,
    });
  };

  try {
    if (!presigned.multipart) {
      if (!presigned.url) {
        throw new ApiError(500, {
          code: 'UPLOAD_FAILED',
          message: 'The upload URL was missing from the response.',
        });
      }
      await putToStorage(presigned.url, file, presigned.headers, {
        signal: handlers.signal,
        onProgress: (loaded) => report(loaded, 0, 1),
      });
      report(file.size, 1, 1);
    } else {
      const partSize = presigned.part_size ?? 16 * 1024 * 1024;
      const parts: CompletedPart[] = [];
      let confirmed = 0;

      for (const part of presigned.parts) {
        const start = (part.part_number - 1) * partSize;
        const chunk = file.slice(start, Math.min(start + partSize, file.size));
        const base = confirmed;
        const { etag } = await putToStorage(part.url, chunk, {}, {
          signal: handlers.signal,
          onProgress: (loaded) => report(base + loaded, parts.length, presigned.parts.length),
        });
        if (!etag) {
          throw new ApiError(500, {
            code: 'UPLOAD_FAILED',
            message: `Object storage did not acknowledge part ${part.part_number}.`,
          });
        }
        parts.push({ part_number: part.part_number, etag: etag.replaceAll('"', '') });
        confirmed += chunk.size;
        report(confirmed, parts.length, presigned.parts.length);
      }

      return await target.complete(meetingId, {
        object_key: presigned.object_key,
        upload_id: presigned.upload_id,
        parts,
        filename,
        content_type: contentType,
        start_processing: true,
      });
    }
  } catch (error) {
    if (presigned.multipart && presigned.upload_id && target.abort) {
      // Leave no dangling multipart uploads paying for storage.
      await target
        .abort({ object_key: presigned.object_key, upload_id: presigned.upload_id })
        .catch(() => undefined);
    }
    throw error;
  }

  return target.complete(meetingId, {
    object_key: presigned.object_key,
    filename,
    content_type: contentType,
    start_processing: true,
  });
}
