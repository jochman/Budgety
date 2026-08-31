'use client';

import type { VoiceProtocolClient } from '@voice-protocol/api-client';
import * as React from 'react';

import { getApiClient } from '@/lib/api';

export function useApi(): VoiceProtocolClient {
  return React.useMemo(() => getApiClient(), []);
}
