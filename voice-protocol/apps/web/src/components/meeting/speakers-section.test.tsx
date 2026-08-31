import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { SpeakersSection } from '@/components/meeting/speakers-section';
import { createStubApi, makeSpeaker, renderWithProviders } from '@/test/utils';

const api = createStubApi();
vi.mock('@/lib/api', () => ({
  getApiClient: () => api,
  proxyUrl: (path: string) => path,
  PROXY_BASE_URL: '/api/proxy',
}));

const SPEAKERS = [
  makeSpeaker({ diarization_label: 'SPEAKER_00', speaking_seconds: 1122 }),
  makeSpeaker({ diarization_label: 'SPEAKER_01', color_index: 1, speaking_seconds: 640 }),
];

beforeEach(() => {
  vi.mocked(api.bulkRenameSpeakers).mockReset();
  vi.mocked(api.bulkRenameSpeakers).mockResolvedValue(SPEAKERS);
});

describe('SpeakersSection', () => {
  it('shows the detected label, speaking time and a voice sample control', () => {
    renderWithProviders(
      <SpeakersSection meetingId="meeting-1" speakers={SPEAKERS} isLoading={false} />,
    );

    expect(screen.getByText(/Detected as SPEAKER_00/)).toBeInTheDocument();
    expect(screen.getByText(/18m 42s speaking/)).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Play voice sample for SPEAKER_00' }),
    ).toBeInTheDocument();
  });

  it('applies names in bulk and asks for a re-analysis', async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <SpeakersSection meetingId="meeting-1" speakers={SPEAKERS} isLoading={false} />,
    );

    await user.type(screen.getByLabelText('Name', { selector: `#speaker-name-${SPEAKERS[0]!.id}` }), 'Alex');
    await user.type(screen.getByLabelText('Name', { selector: `#speaker-name-${SPEAKERS[1]!.id}` }), 'John');
    await user.click(screen.getByRole('button', { name: /apply names and regenerate analysis/i }));

    await waitFor(() => {
      expect(vi.mocked(api.bulkRenameSpeakers)).toHaveBeenCalledWith('meeting-1', {
        speakers: [
          { id: SPEAKERS[0]!.id, display_name: 'Alex' },
          { id: SPEAKERS[1]!.id, display_name: 'John' },
        ],
        reanalyze: true,
      });
    });
  });

  it('can save names without triggering a re-analysis', async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <SpeakersSection meetingId="meeting-1" speakers={SPEAKERS} isLoading={false} />,
    );

    const saveOnly = screen.getByRole('button', { name: /save names only/i });
    expect(saveOnly).toBeDisabled();

    await user.type(screen.getByLabelText('Name', { selector: `#speaker-name-${SPEAKERS[0]!.id}` }), 'Alex');
    expect(saveOnly).toBeEnabled();
    await user.click(saveOnly);

    await waitFor(() => {
      expect(vi.mocked(api.bulkRenameSpeakers)).toHaveBeenCalledWith(
        'meeting-1',
        expect.objectContaining({ reanalyze: false }),
      );
    });
  });

  it('explains that renaming does not re-run transcription', () => {
    renderWithProviders(
      <SpeakersSection meetingId="meeting-1" speakers={SPEAKERS} isLoading={false} />,
    );
    expect(
      screen.getByText(/never re-runs\s+transcription or speaker detection/i),
    ).toBeInTheDocument();
  });
});
