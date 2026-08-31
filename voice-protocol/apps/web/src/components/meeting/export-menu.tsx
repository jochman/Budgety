'use client';

import type { ExportFormat } from '@voice-protocol/shared-types';
import { Download } from 'lucide-react';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useApi } from '@/hooks/use-api';

const FORMATS: { value: ExportFormat; label: string }[] = [
  { value: 'markdown', label: 'Markdown (.md)' },
  { value: 'docx', label: 'Word (.docx)' },
  { value: 'pdf', label: 'PDF (.pdf)' },
  { value: 'json', label: 'JSON (.json)' },
];

export function ExportMenu({ meetingId }: { meetingId: string }) {
  const api = useApi();
  const [includeTranscript, setIncludeTranscript] = React.useState(false);
  const [includeTimestamps, setIncludeTimestamps] = React.useState(true);

  // The export streams through the authenticated proxy, so a plain navigation
  // is enough — no blob has to be buffered in JavaScript.
  const href = (format: ExportFormat) =>
    api.exportUrl(meetingId, {
      format,
      include_transcript: includeTranscript,
      include_timestamps: includeTimestamps,
    });

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm">
          <Download /> Export
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel>Options</DropdownMenuLabel>
        <DropdownMenuCheckboxItem
          checked={includeTranscript}
          onCheckedChange={(checked) => setIncludeTranscript(Boolean(checked))}
          onSelect={(event) => event.preventDefault()}
        >
          Include full transcript
        </DropdownMenuCheckboxItem>
        <DropdownMenuCheckboxItem
          checked={includeTimestamps}
          onCheckedChange={(checked) => setIncludeTimestamps(Boolean(checked))}
          onSelect={(event) => event.preventDefault()}
        >
          Include timestamps
        </DropdownMenuCheckboxItem>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>Download as</DropdownMenuLabel>
        {FORMATS.map((format) => (
          <DropdownMenuItem key={format.value} asChild>
            <a href={href(format.value)} download>
              {format.label}
            </a>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
