// Shown above data that came from the offline cache because the API couldn't be reached
// (DECISION_LOG.md D-041): an ink banner with the copy's age, plus an optional small pill.

import { ageLabel } from '../lib/labels';
import { Banner, Pill } from './ui';

export default function OfflineNotice({ offline, savedAt }: { offline: boolean; savedAt?: number }) {
  if (!offline) return null;
  return (
    <Banner tone="offline">
      {savedAt
        ? `Offline: showing what was saved ${ageLabel(savedAt)}. Pull down to try again.`
        : 'Offline, and nothing saved here yet. Pull down to try again.'}
    </Banner>
  );
}

/** "Saved 3 min ago", beside a heading, while the data on screen is the offline copy. */
export function FreshnessPill({ offline, savedAt }: { offline: boolean; savedAt?: number }) {
  if (!offline || !savedAt) return null;
  return (
    <Pill tone="neutral" icon="dropAge">
      {`Saved ${ageLabel(savedAt)}`}
    </Pill>
  );
}
