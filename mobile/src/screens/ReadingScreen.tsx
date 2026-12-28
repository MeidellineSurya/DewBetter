// Reading a label photo: the photo, a breathing dew drop, and an honest "1 to 4 seconds".
// There's no progress bar, because the API sends one answer at the end. Then the results
// replace this screen, or it says why the scan couldn't finish and what to do next.

import { useEffect, useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { NetworkError } from '../api/client';
import * as api from '../api/endpoints';
import type { ProfileOut } from '../api/types';
import DewLoader from '../components/DewLoader';
import Icon, { type IconName } from '../components/Icon';
import { Button, IconButton, Muted, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { useScanActions } from '../hooks/useScanActions';
import { lensItems } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate, writeCache } from '../storage/cache';
import { colors, space } from '../theme';

type Problem = 'noList' | 'offline' | 'failed';

const PROBLEMS: Record<Problem, { icon: IconName; title: string; body: string }> = {
  noList: {
    icon: 'search',
    title: 'No ingredient list found in this photo',
    body: 'Try again closer to the list, or type it.',
  },
  offline: {
    icon: 'wifiOff',
    title: 'You’re offline',
    body: 'Reading a label needs a connection. Your shelf and past scans still open offline.',
  },
  failed: {
    icon: 'cloud',
    title: 'We couldn’t read this one',
    body: 'Something went wrong on our side, not yours. Try again in a moment.',
  },
};

function lensLine(profile: ProfileOut | undefined): string | null {
  if (!profile) return null;
  const items = lensItems(profile).map((item) => (item.avoid ? `No ${item.label.toLowerCase()}` : item.label));
  return items.length ? `Reading against your profile: ${items.join(' · ')}` : null;
}

export default function ReadingScreen({ route, navigation }: RootStackScreenProps<'Reading'>) {
  const { uri } = route.params;
  const profile = useCachedResource('profile', api.getProfile);
  const { takePhoto, typeList } = useScanActions({ replace: true });
  const [problem, setProblem] = useState<Problem | null>(null);
  const [attempt, setAttempt] = useState(0); // "Try again" counts up, which reads again

  useEffect(() => {
    let active = true; // false once the person leaves or tries again
    api
      .scanPhoto(uri)
      .then(async (scan) => {
        if (!active) return; // the scan may still finish on the server; nothing here waits
        await writeCache(`scan:${scan.id}`, scan); // so Results opens instantly, and offline later
        invalidate('scans');
        if (scan.analysis.ingredients.length === 0) setProblem('noList');
        else navigation.replace('Results', { scanId: scan.id, fresh: true });
      })
      .catch((caught) => {
        if (active) setProblem(caught instanceof NetworkError ? 'offline' : 'failed');
      });
    return () => {
      active = false;
    };
  }, [uri, attempt, navigation]);

  const lens = lensLine(profile.data);
  const shown = problem ? PROBLEMS[problem] : null;

  return (
    <SafeAreaView style={styles.screen} edges={['top', 'bottom', 'left', 'right']} testID="reading">
      <View style={styles.top}>
        <IconButton
          icon="close"
          label={problem ? 'Close' : 'Cancel reading'}
          color={colors.bg}
          onPress={() => navigation.goBack()}
        />
      </View>
      <View style={styles.middle}>
        <Image source={{ uri }} style={styles.photo} accessibilityLabel="Your photo of the label" resizeMode="cover" />
        {shown ? (
          <View style={styles.problem} accessibilityLiveRegion="polite">
            <View style={styles.problemTitle}>
              <Icon name={shown.icon} />
              <Txt variant="headline" style={styles.flex}>
                {shown.title}
              </Txt>
            </View>
            <Txt variant="footnote" color={colors.textOnTint}>
              {shown.body}
            </Txt>
            <View style={styles.problemActions}>
              {problem === 'noList' ? (
                <>
                  <Button title="Retake" size="sm" onPress={takePhoto} style={styles.flex} />
                  <Button title="Type it" size="sm" variant="secondary" onPress={typeList} style={styles.flex} />
                </>
              ) : (
                <Button
                  title="Try again"
                  size="sm"
                  variant="secondary"
                  onPress={() => {
                    setProblem(null);
                    setAttempt(attempt + 1);
                  }}
                  style={styles.flex}
                />
              )}
            </View>
          </View>
        ) : (
          <>
            <DewLoader />
            <View style={styles.status} accessibilityRole="progressbar" accessibilityLabel="Reading your label">
              <Txt variant="display" color={colors.bg} center style={styles.statusTitle}>
                Reading your label…
              </Txt>
              <Txt variant="body" color={colors.onPrimaryMuted} center>
                This usually takes 1 to 4 seconds.
              </Txt>
            </View>
          </>
        )}
      </View>
      {lens && !shown ? (
        <Muted style={styles.lens}>{lens}</Muted>
      ) : null}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.primary, paddingHorizontal: space.gutter },
  top: { flexDirection: 'row' },
  middle: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: space.xl },
  photo: {
    width: 250,
    height: 200,
    borderRadius: 24,
    transform: [{ rotate: '-2deg' }],
    backgroundColor: colors.labelCard,
  },
  status: { gap: space.xs },
  statusTitle: { fontSize: 30, lineHeight: 34 },
  lens: { color: colors.dew, textAlign: 'center', paddingBottom: space.md },
  problem: {
    alignSelf: 'stretch',
    backgroundColor: colors.surface,
    borderRadius: 20,
    padding: space.md,
    gap: space.xs,
  },
  problemTitle: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  problemActions: { flexDirection: 'row', gap: space.xs, marginTop: space.xxs },
  flex: { flex: 1 },
});
