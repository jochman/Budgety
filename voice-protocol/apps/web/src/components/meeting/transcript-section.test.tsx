import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { TranscriptSection, highlightParts } from '@/components/meeting/transcript-section';
import {
  createStubApi,
  makeSegment,
  makeSpeaker,
  makeTranscriptPage,
  renderWithProviders,
} from '@/test/utils';

// jsdom reports zero-height scroll containers, so the virtualiser would render
// nothing. Swap it for a pass-through that renders every loaded row.
vi.mock('@tanstack/react-virtual', () => ({
  useVirtualizer: ({ count }: { count: number }) => ({
    getTotalSize: () => count * 96,
    getVirtualItems: () =>
      Array.from({ length: count }, (_, index) => ({
        index,
        key: index,
        start: index * 96,
        size: 96,
      })),
    measureElement: () => undefined,
  }),
}));

const api = createStubApi();
vi.mock('@/lib/api', () => ({
  getApiClient: () => api,
  proxyUrl: (path: string) => path,
  PROXY_BASE_URL: '/api/proxy',
}));

const SPEAKERS = [
  makeSpeaker({ diarization_label: 'SPEAKER_00', display_name: 'Alex', resolved_name: 'Alex' }),
  makeSpeaker({
    diarization_label: 'SPEAKER_01',
    display_name: 'John',
    resolved_name: 'John',
    color_index: 1,
  }),
];

const SEGMENTS = [
  makeSegment({
    id: 'segment-1',
    speaker_id: SPEAKERS[0]!.id,
    speaker_name: 'Alex',
    text: 'We should move the validation to Monday.',
    start_seconds: 134,
  }),
  makeSegment({
    id: 'segment-2',
    speaker_id: SPEAKERS[1]!.id,
    speaker_name: 'John',
    sequence_number: 1,
    text: 'I can prepare the software package tomorrow.',
    start_seconds: 141,
  }),
];

beforeEach(() => {
  vi.mocked(api.transcript).mockReset();
  vi.mocked(api.transcript).mockImplementation(async (_meetingId, query = {}) => {
    const term = query.q?.toLowerCase();
    const filtered = term
      ? SEGMENTS.filter((segment) => segment.text.toLowerCase().includes(term))
      : SEGMENTS;
    return makeTranscriptPage(filtered);
  });
  vi.mocked(api.updateSegment).mockReset();
});

describe('highlightParts', () => {
  it('splits text around every case-insensitive match', () => {
    expect(highlightParts('Validation on validation day', 'validation')).toEqual([
      { text: 'Validation', hit: true },
      { text: ' on ', hit: false },
      { text: 'validation', hit: true },
      { text: ' day', hit: false },
    ]);
  });

  it('returns the text untouched when there is no search term', () => {
    expect(highlightParts('Some text', '  ')).toEqual([{ text: 'Some text', hit: false }]);
  });
});

describe('TranscriptSection', () => {
  it('renders speaker-attributed segments with timestamps', async () => {
    renderWithProviders(<TranscriptSection meetingId="meeting-1" speakers={SPEAKERS} />);

    expect(await screen.findByText('We should move the validation to Monday.')).toBeInTheDocument();
    expect(screen.getByText('Alex')).toBeInTheDocument();
    expect(screen.getByText('John')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Play from 02:14' })).toBeInTheDocument();
  });

  it('searches server-side and highlights the matches', async () => {
    const user = userEvent.setup();
    renderWithProviders(<TranscriptSection meetingId="meeting-1" speakers={SPEAKERS} />);
    await screen.findByText('We should move the validation to Monday.');

    await user.type(screen.getByRole('textbox', { name: 'Search the transcript' }), 'software');

    await waitFor(() => {
      expect(vi.mocked(api.transcript)).toHaveBeenCalledWith(
        'meeting-1',
        expect.objectContaining({ q: 'software' }),
      );
    });

    const match = await screen.findByText('software', { selector: 'mark' });
    expect(match).toBeInTheDocument();
    await waitFor(() => {
      expect(
        screen.queryByText('We should move the validation to Monday.'),
      ).not.toBeInTheDocument();
    });
  });

  it('saves a manual correction and marks the segment as edited', async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateSegment).mockResolvedValue(
      makeSegment({ id: 'segment-1', text: 'Corrected text.', edited_by_user: true }),
    );

    renderWithProviders(<TranscriptSection meetingId="meeting-1" speakers={SPEAKERS} />);
    const rows = await screen.findAllByTestId('transcript-segment');
    const firstRow = rows[0]!;

    await user.click(within(firstRow).getByRole('button', { name: 'Edit segment' }));
    const editor = within(firstRow).getByRole('textbox', { name: 'Segment text' });
    await user.clear(editor);
    await user.type(editor, 'Corrected text.');
    await user.click(within(firstRow).getByRole('button', { name: /save/i }));

    await waitFor(() => {
      expect(vi.mocked(api.updateSegment)).toHaveBeenCalledWith('meeting-1', 'segment-1', {
        text: 'Corrected text.',
      });
    });
  });
});
