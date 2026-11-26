// One routine: its products and when to use each, plus pausing or deleting it.

import { useState } from 'react';
import { Alert, Pressable, StyleSheet, Switch, Text, View } from 'react-native';

import * as api from '../api/endpoints';
import OfflineNotice from '../components/OfflineNotice';
import { Banner, Button, Card, ErrorText, Heading, Muted, Screen, SectionTitle } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { frequencyLabel, timeOfDayLabel } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';
import { colors, space, type } from '../theme';

export default function RoutineScreen({ route, navigation }: RootStackScreenProps<'Routine'>) {
  const { routineId } = route.params;
  const routine = useCachedResource(`routine:${routineId}`, () => api.getRoutine(routineId));
  const [error, setError] = useState('');

  async function act(work: () => Promise<unknown>) {
    setError('');
    try {
      await work();
      invalidate(`routine:${routineId}`, 'routines');
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Something went wrong.');
    }
  }

  function confirmDelete() {
    Alert.alert('Delete this routine?', 'Your products are kept.', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Delete',
        style: 'destructive',
        onPress: () =>
          act(async () => {
            await api.deleteRoutine(routineId);
            navigation.goBack();
          }),
      },
    ]);
  }

  if (routine.notFound) {
    return (
      <Screen>
        <Banner tone="warning">This routine no longer exists.</Banner>
      </Screen>
    );
  }

  const data = routine.data;
  return (
    <Screen onRefresh={routine.refresh}>
      <OfflineNotice offline={routine.offline} savedAt={routine.savedAt} />
      {data ? (
        <>
          <Heading>{data.name}</Heading>
          <Card style={styles.row}>
            <View style={styles.grow}>
              <Text style={styles.label}>Active</Text>
              <Muted>Paused routines stay saved but aren’t scheduled.</Muted>
            </View>
            <Switch
              value={data.is_active}
              onValueChange={(value) => act(() => api.updateRoutine(routineId, { is_active: value }))}
              trackColor={{ true: colors.primary }}
              accessibilityLabel="Active"
            />
          </Card>

          <SectionTitle>Products</SectionTitle>
          {data.rules.length === 0 ? <Muted>No products in this routine yet.</Muted> : null}
          {data.rules.map((rule) => (
            <Card key={rule.product_id} style={styles.row}>
              <Pressable
                style={styles.grow}
                accessibilityRole="button"
                onPress={() =>
                  navigation.navigate('ScheduleRule', { routineId, productId: rule.product_id })
                }
              >
                <Text style={styles.label}>{rule.product_name}</Text>
                <Muted>
                  {timeOfDayLabel(rule.time_of_day)} · {frequencyLabel(rule.frequency)}
                </Muted>
              </Pressable>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`Remove ${rule.product_name}`}
                onPress={() => act(() => api.removeFromRoutine(routineId, rule.product_id))}
              >
                <Text style={styles.remove}>Remove</Text>
              </Pressable>
            </Card>
          ))}
          <Button
            title="Add a product"
            variant="secondary"
            onPress={() => navigation.navigate('ScheduleRule', { routineId })}
          />
          <ErrorText>{error}</ErrorText>
          <Button title="Delete routine" variant="danger" onPress={confirmDelete} />
        </>
      ) : (
        <Muted>Loading…</Muted>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  grow: { flex: 1, gap: 2 },
  label: { fontSize: type.body, fontWeight: '600', color: colors.text },
  remove: { color: colors.warning, fontWeight: '600' },
});
