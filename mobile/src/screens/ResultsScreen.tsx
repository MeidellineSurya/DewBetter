// One scan's results: flags for this user, clashes with their products, and the ingredients.

import { getScan } from '../api/endpoints';
import AnalysisView from '../components/AnalysisView';
import OfflineNotice from '../components/OfflineNotice';
import { Banner, Button, Muted, Screen } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { cleanupNote } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';

export default function ResultsScreen({ route, navigation }: RootStackScreenProps<'Results'>) {
  const { scanId } = route.params;
  const scan = useCachedResource(`scan:${scanId}`, () => getScan(scanId));
  const note = scan.data ? cleanupNote(scan.data.cleanup_method) : null;

  return (
    <Screen onRefresh={scan.refresh}>
      <OfflineNotice offline={scan.offline} savedAt={scan.savedAt} />
      {scan.notFound ? <Banner tone="warning">This scan no longer exists.</Banner> : null}
      {scan.error ? <Banner tone="warning">{scan.error}</Banner> : null}
      {!scan.data && !scan.notFound && !scan.error ? <Muted>Loading…</Muted> : null}

      {scan.data ? (
        <>
          {note ? (
            <Banner tone={scan.data.cleanup_method === 'splitter_fallback' ? 'caution' : 'info'}>
              {note}
            </Banner>
          ) : null}
          {scan.data.analysis.ingredients.length === 0 ? (
            <Banner tone="caution">
              No ingredient list found in this photo. Try again closer to the list, or type it.
            </Banner>
          ) : (
            <Button
              title="Save as a product"
              onPress={() =>
                navigation.navigate('ProductEdit', {
                  ingredients: scan.data!.analysis.ingredients.map((entry) => entry.name),
                })
              }
            />
          )}
          <AnalysisView analysis={scan.data.analysis} />
        </>
      ) : null}
    </Screen>
  );
}
