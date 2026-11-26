// Shown above data that came from the offline cache because the API couldn't be reached.

import { ageLabel } from '../lib/labels';
import { Banner } from './ui';

export default function OfflineNotice({ offline, savedAt }: { offline: boolean; savedAt?: number }) {
  if (!offline) return null;
  return (
    <Banner tone="caution">
      {savedAt
        ? `Offline: showing what was saved ${ageLabel(savedAt)}. Pull down to try again.`
        : "Offline, and nothing saved here yet. Pull down to try again."}
    </Banner>
  );
}
