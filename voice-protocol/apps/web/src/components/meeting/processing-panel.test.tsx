import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ProcessingPanel } from '@/components/meeting/processing-panel';
import { createStubApi, makeStatus, renderWithProviders } from '@/test/utils';

const api = createStubApi();
vi.mock('@/lib/api', () => ({
  getApiClient: () => api,
  proxyUrl: (path: string) => path,
  PROXY_BASE_URL: '/api/proxy',
}));

beforeEach(() => {
  vi.mocked(api.retry).mockReset();
  vi.mocked(api.retry).mockResolvedValue(makeStatus());
});

describe('ProcessingPanel', () => {
  it('lists every pipeline stage with its own state rather than one spinner', () => {
    renderWithProviders(
      <ProcessingPanel meetingId="meeting-1" status={makeStatus()} streaming />,
    );

    expect(screen.getByText('Preparing audio')).toBeInTheDocument();
    expect(screen.getByText('Transcribing')).toBeInTheDocument();
    expect(screen.getByText('Detecting speakers')).toBeInTheDocument();
    expect(screen.getByText('Aligning speakers')).toBeInTheDocument();
    expect(screen.getByText('Generating protocol')).toBeInTheDocument();

    expect(screen.getByText('Completed in 12s')).toBeInTheDocument();
    expect(screen.getAllByText('63%').length).toBeGreaterThan(0);
    expect(screen.getByText('2m 08s elapsed')).toBeInTheDocument();
    expect(screen.getByText('Live')).toBeInTheDocument();
  });

  it('offers a diarization-only retry when speaker detection fails', async () => {
    const user = userEvent.setup();
    const failed = makeStatus({
      status: 'failed',
      stage: 'diarization',
      progress: 0.55,
      diarization_outcome: 'failed',
      failure_reason: 'Speaker detection failed.',
      jobs: [
        {
          stage: 'preprocess',
          status: 'succeeded',
          progress: 1,
          attempts: 1,
          started_at: null,
          completed_at: null,
          duration_seconds: 12,
          error: null,
          error_code: null,
        },
        {
          stage: 'transcription',
          status: 'succeeded',
          progress: 1,
          attempts: 1,
          started_at: null,
          completed_at: null,
          duration_seconds: 240,
          error: null,
          error_code: null,
        },
        {
          stage: 'diarization',
          status: 'failed',
          progress: 0,
          attempts: 2,
          started_at: null,
          completed_at: null,
          duration_seconds: null,
          error: 'pyannote pipeline could not be loaded',
          error_code: 'DIARIZATION_FAILED',
        },
      ],
    });

    renderWithProviders(<ProcessingPanel meetingId="meeting-1" status={failed} streaming={false} />);

    expect(screen.getByText('Processing failed')).toBeInTheDocument();
    expect(screen.getByText(/pyannote pipeline could not be loaded · attempt 2/)).toBeInTheDocument();
    expect(screen.getByText(/Retrying it reuses the existing transcript/)).toBeInTheDocument();

    // Succeeded stages are retryable too, so pick the row that actually failed.
    const retryButtons = screen.getAllByRole('button', { name: /retry/i });
    await user.click(retryButtons[2]!);

    await waitFor(() => {
      expect(vi.mocked(api.retry)).toHaveBeenCalledWith('meeting-1', 'diarization');
    });
  });

  it('resumes from the failed stage without naming one explicitly', async () => {
    const user = userEvent.setup();
    const failed = makeStatus({ status: 'failed', failure_reason: 'Analysis failed.' });

    renderWithProviders(<ProcessingPanel meetingId="meeting-1" status={failed} streaming={false} />);
    await user.click(screen.getByRole('button', { name: /resume from the failed stage/i }));

    await waitFor(() => {
      expect(vi.mocked(api.retry)).toHaveBeenCalledWith('meeting-1', undefined);
    });
  });
});
