// Every recent scan, newest first. Reopening one re-checks it against the current profile.

import { Pressable, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import Icon from '../components/Icon';
import LabelSwatch from '../components/LabelSwatch';
import OfflineNotice from '../components/OfflineNotice';
import { EmptyState, Heading, Muted, Screen, TopBar, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { ageLabel, shortDate } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { space } from '../theme';

export default function AllScansScreen({ navigation }: RootStackScreenProps<'AllScans'>) {
  const scans = useCachedResource('scans', api.listScans);
  return (
    <Screen onRefresh={scans.refresh}>
      <TopBar onBack={() => navigation.goBack()} />
      <Heading>All scans</Heading>
      <OfflineNotice offline={scans.offline} savedAt={scans.savedAt} />
      {scans.data?.length === 0 ? (
        <EmptyState title="No scans yet" body="Any skincare label works, even products no database knows." />
      ) : null}
      {scans.data?.map((scan) => (
        <Pressable
          key={scan.id}
          accessibilityRole="button"
          onPress={() => navigation.navigate('Results', { scanId: scan.id })}
          style={({ pressed }) => [styles.row, pressed && styles.pressed]}
        >
          <LabelSwatch text={scan.raw_text} height={48} fontSize={5.5} paddingTop={6} borderRadius={14} style={styles.thumb} />
          <View style={styles.flex}>
            <Txt variant="headline">{`Scan · ${shortDate(new Date(scan.created_at))}`}</Txt>
            <Muted>{`${scan.input_method === 'typed' ? 'Typed list' : 'Photo'} · ${ageLabel(Date.parse(scan.created_at))}`}</Muted>
          </View>
          <Icon name="chevron" />
        </Pressable>
      ))}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 56 },
  thumb: { width: 48, paddingHorizontal: 6 },
  pressed: { opacity: 0.7 },
  flex: { flex: 1 },
});
