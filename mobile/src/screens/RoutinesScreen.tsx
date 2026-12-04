// The Routines tab: named sets of products, each with when to use them. Paused routines go
// dashed and quiet, and say what pausing means.

import { StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { ConflictOut, RoutineOut, TimeOfDay } from '../api/types';
import Icon from '../components/Icon';
import OfflineNotice from '../components/OfflineNotice';
import { Button, Card, EmptyState, Heading, IconButton, Muted, Pill, Screen, SectionTitle, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { shortDay } from '../lib/plans';
import { clashesInRoutine } from '../lib/shelf';
import type { MainTabScreenProps } from '../navigation/types';
import { colors, space } from '../theme';

const TIME_PILLS: Record<TimeOfDay, { label: string; tone: 'am' | 'pm' | 'neutral'; icon: 'sun' | 'moon' | 'both' | 'either' }> = {
  am: { label: 'Morning', tone: 'am', icon: 'sun' },
  pm: { label: 'Evening', tone: 'pm', icon: 'moon' },
  both: { label: 'Morning and evening', tone: 'neutral', icon: 'both' },
  either: { label: 'Either', tone: 'neutral', icon: 'either' },
};

function RoutineCard({
  routine,
  conflicts,
  onPress,
}: {
  routine: RoutineOut;
  conflicts: ConflictOut[];
  onPress: () => void;
}) {
  const times = [...new Set(routine.rules.map((rule) => rule.time_of_day))];
  const apart = clashesInRoutine(routine, conflicts).length;
  const count = routine.rules.length;
  return (
    <Card
      dashed={!routine.is_active}
      onPress={onPress}
      accessibilityLabel={`${routine.name}, ${routine.is_active ? 'active' : 'paused'}, ${count} products`}
      testID={`routine-card-${routine.name}`}
    >
      <View style={styles.cardTop}>
        <Txt variant="title" color={routine.is_active ? colors.text : colors.textMuted} style={styles.flex}>
          {routine.name}
        </Txt>
        {routine.is_active ? (
          <Pill tone="ok" icon="check">
            Active
          </Pill>
        ) : (
          <Pill tone="neutral" icon="pause">
            Paused
          </Pill>
        )}
      </View>
      {routine.is_active ? (
        <>
          <View style={styles.pills}>
            {times.map((time) => (
              <Pill key={time} tone={TIME_PILLS[time].tone} icon={TIME_PILLS[time].icon}>
                {TIME_PILLS[time].label}
              </Pill>
            ))}
            <Pill tone="neutral">{count === 1 ? '1 product' : `${count} products`}</Pill>
            {apart ? (
              <Pill tone="clash" icon="clash">
                {apart === 1 ? '1 pair kept apart' : `${apart} pairs kept apart`}
              </Pill>
            ) : null}
          </View>
          <Muted>{count ? routine.rules.map((rule) => rule.product_name).join(' · ') : 'No products yet'}</Muted>
        </>
      ) : (
        <Muted>Left out of your plan while paused</Muted>
      )}
    </Card>
  );
}

export default function RoutinesScreen({ navigation }: MainTabScreenProps<'Routines'>) {
  const routines = useCachedResource('routines', api.listRoutines);
  const conflicts = useCachedResource('conflicts', api.listConflicts);
  const calendar = useCachedResource('calendar', api.getCalendar);
  const current = useCachedResource('plan:current', api.getCurrentPlan);
  const all = routines.data ?? [];
  const active = all.filter((routine) => routine.is_active);
  const paused = all.filter((routine) => !routine.is_active);

  return (
    <Screen onRefresh={() => Promise.all([routines.refresh(), conflicts.refresh(), current.refresh()])} testID="routines">
      <View style={styles.header}>
        <Heading>Routines</Heading>
        <IconButton icon="plus" label="New routine" onPress={() => navigation.navigate('NewRoutine', {})} testID="routine-new" />
      </View>
      <OfflineNotice offline={routines.offline} savedAt={routines.savedAt} />

      {active.length ? (
        <Card
          style={styles.plan}
          onPress={() => navigation.navigate('PlanWeek', current.data ? { planId: current.data.id } : {})}
          accessibilityLabel="Plan my week"
          testID="plan-my-week"
        >
          <View style={styles.planIcon}>
            <Icon name="calendar" color={colors.primary} />
          </View>
          <View style={styles.flex}>
            <Txt variant="headline">Plan my week</Txt>
            <Muted>
              {current.data
                ? `Planned until ${shortDay(current.data.last_day)}. Plan again any time.`
                : 'DewBetter picks the days and keeps clashes apart. You see the whole week before anything is saved.'}
            </Muted>
            {calendar.data?.google === 'needs_reconnect' ? (
              <Txt variant="footnote" color={colors.caution}>
                Google Calendar needs reconnecting
              </Txt>
            ) : null}
          </View>
          <Icon name="chevron" />
        </Card>
      ) : null}

      {routines.data && all.length === 0 ? (
        <EmptyState
          art={<Icon name="moon" size={26} color={colors.pm} />}
          title="No routines yet"
          body="Group products into a routine, like “Evening”. Set when and how often, and we’ll keep clashing ones apart."
          action={<Button title="New routine" icon="plus" variant="secondary" onPress={() => navigation.navigate('NewRoutine', {})} />}
        />
      ) : null}

      {active.length ? <SectionTitle>{`Active · ${active.length}`}</SectionTitle> : null}
      {active.map((routine) => (
        <RoutineCard
          key={routine.id}
          routine={routine}
          conflicts={conflicts.data ?? []}
          onPress={() => navigation.navigate('Routine', { routineId: routine.id })}
        />
      ))}
      {paused.length ? <SectionTitle>{`Paused · ${paused.length}`}</SectionTitle> : null}
      {paused.map((routine) => (
        <RoutineCard
          key={routine.id}
          routine={routine}
          conflicts={conflicts.data ?? []}
          onPress={() => navigation.navigate('Routine', { routineId: routine.id })}
        />
      ))}
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  plan: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  planIcon: {
    width: 44,
    height: 44,
    borderRadius: 14,
    backgroundColor: colors.primarySoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  cardTop: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  pills: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  flex: { flex: 1 },
});
