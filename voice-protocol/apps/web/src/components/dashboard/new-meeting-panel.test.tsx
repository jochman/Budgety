import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  NewMeetingPanel,
  hasSupportedExtension,
  resolveExpectedSpeakers,
} from '@/components/dashboard/new-meeting-panel';
import { createStubApi, makeMeeting, renderWithProviders } from '@/test/utils';

const push = vi.fn();
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push, refresh: vi.fn() }),
}));

const api = createStubApi();
vi.mock('@/lib/api', () => ({
  getApiClient: () => api,
  proxyUrl: (path: string) => path,
  PROXY_BASE_URL: '/api/proxy',
}));

beforeEach(() => {
  push.mockReset();
  vi.mocked(api.createMeeting).mockReset().mockResolvedValue(makeMeeting({ status: 'created' }));
  vi.mocked(api.uploadRecording).mockReset().mockResolvedValue(makeMeeting({ status: 'queued' }));
});

function selectFile(name = 'review.m4a') {
  const input = screen.getByTestId('recording-input') as HTMLInputElement;
  return userEvent.upload(input, new File([new Uint8Array(4096)], name, { type: 'audio/mp4' }));
}

describe('hasSupportedExtension', () => {
  it('accepts the documented audio and video containers', () => {
    for (const name of ['a.wav', 'a.mp3', 'a.m4a', 'a.flac', 'a.mp4', 'a.mov', 'a.webm']) {
      expect(hasSupportedExtension(name)).toBe(true);
    }
  });

  it('rejects anything else', () => {
    expect(hasSupportedExtension('notes.txt')).toBe(false);
    expect(hasSupportedExtension('archive.zip')).toBe(false);
    expect(hasSupportedExtension('noextension')).toBe(false);
  });
});

describe('NewMeetingPanel', () => {
  it('derives a title from the filename and enables the upload button', async () => {
    renderWithProviders(<NewMeetingPanel workspaceId="workspace-1" />);
    expect(screen.getByRole('button', { name: /upload and process/i })).toBeDisabled();

    await selectFile('bmw-integration-meeting.m4a');

    expect(screen.getByLabelText('Meeting title')).toHaveValue('bmw integration meeting');
    expect(screen.getByRole('button', { name: /upload and process/i })).toBeEnabled();
  });

  it('creates the meeting, uploads to object storage and opens the workspace', async () => {
    const user = userEvent.setup();
    renderWithProviders(<NewMeetingPanel workspaceId="workspace-1" />);

    await selectFile('review.m4a');
    await user.click(screen.getByRole('button', { name: /upload and process/i }));

    await waitFor(() => {
      expect(vi.mocked(api.createMeeting)).toHaveBeenCalledWith(
        expect.objectContaining({ title: 'review', workspace_id: 'workspace-1' }),
      );
    });

    await waitFor(() => {
      expect(vi.mocked(api.uploadRecording)).toHaveBeenCalledWith(
        'meeting-1',
        expect.any(File),
        'review.m4a',
        expect.objectContaining({ onProgress: expect.any(Function) }),
      );
    });

    await waitFor(() => expect(push).toHaveBeenCalledWith('/meetings/meeting-1'));
  });

  it('refuses an unsupported file without creating a meeting', async () => {
    renderWithProviders(<NewMeetingPanel workspaceId="workspace-1" />);
    await selectFile('notes.txt');

    expect(screen.queryByText('notes.txt')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /upload and process/i })).toBeDisabled();
    expect(vi.mocked(api.createMeeting)).not.toHaveBeenCalled();
  });

  it('sends no speaker constraint by default', async () => {
    const user = userEvent.setup();
    renderWithProviders(<NewMeetingPanel workspaceId="workspace-1" />);
    await selectFile();
    await user.click(screen.getByRole('button', { name: /upload and process/i }));

    await waitFor(() => {
      expect(vi.mocked(api.createMeeting)).toHaveBeenCalledWith(
        expect.objectContaining({ expected_speakers: null }),
      );
    });
  });
});

describe('resolveExpectedSpeakers', () => {
  it('leaves the count to diarization on Auto', () => {
    expect(resolveExpectedSpeakers('auto', '6')).toBeNull();
  });

  it('passes a preset count straight through', () => {
    expect(resolveExpectedSpeakers('3', '')).toBe(3);
  });

  it('uses the custom field only when Custom is chosen', () => {
    expect(resolveExpectedSpeakers('custom', '7')).toBe(7);
    expect(resolveExpectedSpeakers('2', '7')).toBe(2);
  });

  it('falls back to Auto for out-of-range or unparseable input', () => {
    expect(resolveExpectedSpeakers('custom', '0')).toBeNull();
    expect(resolveExpectedSpeakers('custom', '99')).toBeNull();
    expect(resolveExpectedSpeakers('custom', 'many')).toBeNull();
  });
});
