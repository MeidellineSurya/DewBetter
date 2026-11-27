// One routine: its products in order with when to use each, any never-together pair inside it
// shown on a week strip with whether it fits, and pausing or deleting the routine.

import { useState } from 'react';
import { Alert, Pressable, StyleSheet, Switch, View } from 'react-native';

import * as api from '../api/endpoints';
import type { ConflictOut, RoutineOut, ScheduleRuleOut } from '../api/types';
import { clashIcon } from '../components/flags';
import Icon from '../components/Icon';
import OfflineNotice from '../components/OfflineNotice';
import {
  Banner,
  Button,
  Card,
  ErrorText,
  Heading,
  IconButton,
  LinkButton,
  Muted,
  Screen,
  SectionTitle,
  TopBar,
  Txt,
} from '../components/ui';
import WeekStrip from '../components/WeekStrip';
import { useCachedResource } from '../hooks/useCachedResource';
import { frequencyLabel, interactionLabel, timeOfDayLabel } from '../lib/labels';
import { clashesInRoutine } from '../lib/shelf';
import { possibleWeek } from '../lib/week';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';
import { colors, fonts, radius, space } from '../theme';

/** A short row label for the week strip: the product name's last word, e.g. "Serum". */
function stripLabel(name: string): string {
  const last = name.trim().split(/\s+/).pop() ?? name;
  return last.charAt(0).toUpperCase() + last.slice(1);
}

function sessionWord(a: ScheduleRuleOut, b: ScheduleRuleOut): string {
  if (a.time_of_day === 'pm' && b.time_of_day === 'pm') return 'evenings';
  if (a.time_of_day === 'am' && b.time_of_day === 'am') return 'mornings';
  return 'days';
}

function fitMessage(fits: boolean, a: ScheduleRuleOut, b: ScheduleRuleOut, kind: ConflictOut['kind']): string {
  if (!fits) return 'Doesn’t fit: change how often one of them is used.';
  const everyOther = (rule: ScheduleRuleOut) => rule.frequency.kind === 'every_n_days' && rule.frequency.every_n_days === 2;
  if (everyOther(a) && everyOther(b) && a.time_of_day === 'pm' && b.time_of_day === 'pm') {
    return 'Fits: both are every other evening, so they can alternate.';
  }
  if (kind === 'avoid_same_session') return 'Fits: they can be used at different times of day.';
  return 'Fits: they can go on different days.';
}

/** A never-together pair inside the routine, with a possible week and whether it fits. */
function PairCard({ routine, conflict }: { routine: RoutineOut; conflict: ConflictOut }) {
  const [first, second] = conflict.products.map((product) => routine.rules.find((rule) => rule.product_id === product.id)!);
  const week = possibleWeek(
    [first, second].map((rule) => ({ key: rule.product_id, time: rule.time_of_day, frequency: rule.frequency })),
    [{ a: first.product_id, b: second.product_id, kind: conflict.kind }],
  );
  return (
    <Card tone="clash" style={styles.pair}>
      <View style={styles.pairTitle}>
        <Icon name={clashIcon(conflict.kind)} />
        <Txt variant="headline" style={styles.flex}>
          {`${first.product_name} and ${second.product_name}: ${interactionLabel(conflict.kind).toLowerCase()}`}
        </Txt>
      </View>
      <WeekStrip
        session={sessionWord(first, second)}
        rows={[
          { label: stripLabel(first.product_name), days: week.days[first.product_id] ?? [], look: 'solid' },
          { label: stripLabel(second.product_name), days: week.days[second.product_id] ?? [], look: 'light' },
        ]}
      />
      <View style={styles.fit}>
        <Icon name={week.fits ? 'check' : 'caution'} size={15} color={week.fits ? colors.primary : colors.caution} />
        <Txt variant="footnote" color={week.fits ? colors.primary : colors.caution} style={[styles.flex, styles.fitText]}>
          {fitMessage(week.fits, first, second, conflict.kind)}
        </Txt>
      </View>
    </Card>
  );
}

export default function RoutineScreen({ route, navigation }: RootStackScreenProps<'Routine'>) {
  const { routineId } = route.params;
  const routine = useCachedResource(`routine:${routineId}`, () => api.getRoutine(routineId));
  const conflicts = useCachedResource('conflicts', api.listConflicts);
  const [error, setError] = useState('');
  const [ordering, setOrdering] = useState(false); // "Edit order": rows get move up / down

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
        <TopBar onBack={() => navigation.goBack()} />
        <Banner tone="info">This routine no longer exists.</Banner>
      </Screen>
    );
  }

  const data = routine.data;
  const pairs = data ? clashesInRoutine(data, conflicts.data ?? []) : [];

  /** Swap a product with its neighbour and save the whole order. */
  function move(index: number, by: -1 | 1) {
    if (!data) return;
    const ids = data.rules.map((rule) => rule.product_id);
    [ids[index], ids[index + by]] = [ids[index + by], ids[index]];
    act(() => api.setRoutineOrder(routineId, ids));
  }

  return (
    <Screen onRefresh={() => Promise.all([routine.refresh(), conflicts.refresh()])} testID="routine">
      <TopBar
        onBack={() => navigation.goBack()}
        right={
          data && data.rules.length > 1 ? (
            <LinkButton title={ordering ? 'Done' : 'Edit order'} onPress={() => setOrdering(!ordering)} testID="routine-edit-order" />
          ) : null
        }
      />
      <OfflineNotice offline={routine.offline} savedAt={routine.savedAt} />
      {data ? (
        <>
          <View style={styles.titleRow}>
            <View style={styles.flex}>
              <Heading>{data.name}</Heading>
            </View>
            <Muted>{data.is_active ? 'Active' : 'Paused'}</Muted>
            <Switch
              value={data.is_active}
              onValueChange={(value) => act(() => api.updateRoutine(routineId, { is_active: value }))}
              trackColor={{ true: colors.primary }}
              accessibilityLabel="Routine active"
              testID="routine-active"
            />
          </View>
          {!data.is_active ? <Muted>Paused routines stay saved but aren’t scheduled.</Muted> : null}

          <SectionTitle>In this order</SectionTitle>
          {data.rules.length === 0 ? <Muted>No products in this routine yet.</Muted> : null}
          {data.rules.map((rule, index) => (
            <View key={rule.product_id} style={styles.productRow}>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`${index + 1}. ${rule.product_name}, ${timeOfDayLabel(rule.time_of_day)}, ${frequencyLabel(rule.frequency)}. Change when`}
                onPress={() => navigation.navigate('ScheduleRule', { routineId, productId: rule.product_id })}
                style={({ pressed }) => [styles.productMain, pressed && styles.pressed]}
                testID={`rule-${rule.product_name}`}
              >
                <View style={styles.number}>
                  <Txt variant="caption" color={colors.pm} style={styles.numberText}>
                    {index + 1}
                  </Txt>
                </View>
                <View style={styles.flex}>
                  <Txt variant="headline">{rule.product_name}</Txt>
                  <View style={styles.when}>
                    <Icon name={rule.time_of_day === 'am' ? 'sun' : rule.time_of_day === 'pm' ? 'moon' : rule.time_of_day} size={15} color={colors.textMuted} />
                    <Muted>{`${timeOfDayLabel(rule.time_of_day)} · ${frequencyLabel(rule.frequency)}`}</Muted>
                  </View>
                </View>
              </Pressable>
              {ordering ? (
                <>
                  {index > 0 ? (
                    <IconButton
                      icon="up"
                      label={`Move ${rule.product_name} up`}
                      onPress={() => move(index, -1)}
                      testID={`move-up-${rule.product_name}`}
                    />
                  ) : null}
                  {index < data.rules.length - 1 ? (
                    <IconButton
                      icon="down"
                      label={`Move ${rule.product_name} down`}
                      onPress={() => move(index, 1)}
                      testID={`move-down-${rule.product_name}`}
                    />
                  ) : null}
                </>
              ) : (
                <IconButton
                  icon="close"
                  label={`Remove ${rule.product_name}`}
                  color={colors.textMuted}
                  onPress={() => act(() => api.removeFromRoutine(routineId, rule.product_id))}
                />
              )}
            </View>
          ))}
          <LinkButton
            title="Add a product from your shelf"
            icon="plus"
            onPress={() => navigation.navigate('ScheduleRule', { routineId })}
            testID="routine-add-product"
          />

          {pairs.map((conflict) => (
            <PairCard key={conflict.id} routine={data} conflict={conflict} />
          ))}

          <ErrorText>{error}</ErrorText>
          <Button title="Delete routine" icon="trash" variant="danger" onPress={confirmDelete} style={styles.delete} />
        </>
      ) : (
        <Muted>Loading…</Muted>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  titleRow: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  productRow: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: 60,
    paddingLeft: space.sm,
    paddingRight: 6,
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
  },
  productMain: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: space.xs },
  number: {
    width: 26,
    height: 26,
    borderRadius: 13,
    backgroundColor: colors.pmSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  numberText: { fontFamily: fonts.mono },
  when: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  pair: { gap: 10, marginTop: space.xs },
  pairTitle: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  fit: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  fitText: { fontFamily: fonts.semibold },
  delete: { marginTop: space.md },
  pressed: { opacity: 0.7 },
  flex: { flex: 1 },
});
