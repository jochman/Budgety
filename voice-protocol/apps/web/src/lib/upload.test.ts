import type { CompletedPart, PresignResponse } from '@voice-protocol/shared-types';
import { uploadRecording } from '@voice-protocol/api-client';
import { beforeEach, describe, expect, it, vi } from 'vitest';

/**
 * The uploader talks to object storage over `XMLHttpRequest` (browsers do not
 * report progress for `fetch` request bodies), so the tests drive a stub.
 */
interface SentRequest {
  url: string;
  size: number;
}

const sent: SentRequest[] = [];
let failOnPart: number | null = null;

class StubXhr {
  upload = { onprogress: null as ((event: ProgressEvent) => void) | null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  status = 200;

  private url = '';
  private index = 0;

  open(_method: string, url: string) {
    this.url = url;
  }

  setRequestHeader() {}

  getResponseHeader(name: string): string | null {
    return name.toLowerCase() === 'etag' ? `"etag-${this.index}"` : null;
  }

  send(body: Blob) {
    this.index = sent.length + 1;
    sent.push({ url: this.url, size: body.size });
    if (failOnPart !== null && this.index === failOnPart) {
      this.status = 500;
      this.onload?.();
      return;
    }
    this.upload.onprogress?.({ lengthComputable: true, loaded: body.size } as ProgressEvent);
    this.onload?.();
  }

  abort() {
    this.onabort?.();
  }
}

beforeEach(() => {
  sent.length = 0;
  failOnPart = null;
  vi.stubGlobal('XMLHttpRequest', StubXhr);
});

function singlePresign(): PresignResponse {
  return {
    object_key: 'workspaces/w/meetings/m/recording.wav',
    upload_id: null,
    multipart: false,
    part_size: null,
    url: 'https://storage.example/put',
    parts: [],
    expires_in: 900,
    headers: { 'content-type': 'audio/wav' },
  };
}

function multipartPresign(partSize: number, partCount: number): PresignResponse {
  return {
    object_key: 'workspaces/w/meetings/m/recording.wav',
    upload_id: 'upload-1',
    multipart: true,
    part_size: partSize,
    url: null,
    parts: Array.from({ length: partCount }, (_, index) => ({
      part_number: index + 1,
      url: `https://storage.example/part/${index + 1}`,
    })),
    expires_in: 900,
    headers: {},
  };
}

describe('uploadRecording', () => {
  it('sends a small file with a single PUT and then confirms it', async () => {
    const presign = vi.fn().mockResolvedValue(singlePresign());
    const complete = vi.fn().mockResolvedValue({ id: 'meeting-1' });
    const file = new Blob([new Uint8Array(2048)], { type: 'audio/wav' });
    const progress: number[] = [];

    await uploadRecording({ presign, complete }, 'meeting-1', file, 'review.wav', {
      onProgress: (event) => progress.push(event.ratio),
    });

    expect(presign).toHaveBeenCalledWith({
      meeting_id: 'meeting-1',
      filename: 'review.wav',
      content_type: 'audio/wav',
      size_bytes: 2048,
    });
    expect(sent).toEqual([{ url: 'https://storage.example/put', size: 2048 }]);
    expect(progress.at(-1)).toBe(1);

    // Processing is queued by `upload-complete`, never by the browser.
    expect(complete).toHaveBeenCalledWith(
      'meeting-1',
      expect.objectContaining({
        object_key: 'workspaces/w/meetings/m/recording.wav',
        start_processing: true,
      }),
    );
  });

  it('splits a large file into parts and reports each ETag', async () => {
    const partSize = 1024;
    const presign = vi.fn().mockResolvedValue(multipartPresign(partSize, 3));
    const complete = vi.fn().mockResolvedValue({ id: 'meeting-1' });
    const file = new Blob([new Uint8Array(2560)], { type: 'audio/wav' });

    await uploadRecording({ presign, complete }, 'meeting-1', file, 'long.wav');

    expect(sent.map((request) => request.size)).toEqual([1024, 1024, 512]);

    const parts = (complete.mock.calls[0]?.[1] as { parts: CompletedPart[] }).parts;
    expect(parts).toEqual([
      { part_number: 1, etag: 'etag-1' },
      { part_number: 2, etag: 'etag-2' },
      { part_number: 3, etag: 'etag-3' },
    ]);
  });

  it('aborts the multipart upload when a part fails so storage is not left paying for it', async () => {
    failOnPart = 2;
    const presign = vi.fn().mockResolvedValue(multipartPresign(1024, 3));
    const complete = vi.fn();
    const abort = vi.fn().mockResolvedValue({ ok: true });
    const file = new Blob([new Uint8Array(2560)], { type: 'audio/wav' });

    await expect(
      uploadRecording({ presign, complete, abort }, 'meeting-1', file, 'long.wav'),
    ).rejects.toThrow();

    expect(abort).toHaveBeenCalledWith({
      object_key: 'workspaces/w/meetings/m/recording.wav',
      upload_id: 'upload-1',
    });
    expect(complete).not.toHaveBeenCalled();
  });
});
