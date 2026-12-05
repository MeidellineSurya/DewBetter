// Saving the data export as a file the person can keep or send on. Kept apart from the screen
// so the file name can be unit tested.

import { Share } from 'react-native';

import { File, Paths } from 'expo-file-system';

import { exportAccount } from '../api/endpoints';
import { isoDay } from './plans';

export function exportFileName(today: Date): string {
  return `dewbetter-export-${isoDay(today)}.json`;
}

/** Fetch the export, write it to the app's cache folder, and open the share sheet with it.
 * The file stays on the phone only until the system clears the cache. */
export async function shareExport(): Promise<void> {
  const data = await exportAccount();
  const file = new File(Paths.cache, exportFileName(new Date()));
  await file.write(JSON.stringify(data, null, 2));
  await Share.share({ url: file.uri, title: 'Your DewBetter data' });
}
