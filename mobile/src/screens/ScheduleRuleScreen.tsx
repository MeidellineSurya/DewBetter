// When a product is used in a routine: time of day and how often. Also adds products to
// routines. A week strip previews one possible week, live, and ghosts any product in the
// routine that this one mustn't share a day with, to show they won't collide.

import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { Frequency, TimeOfDay } from '../api/types';
import Icon, { type IconName } from '../components/Icon';
import {
  Button,
  Card,
  Chip,
  ChipRow,
  ErrorText,
  Heading,
  IconButton,
  Muted,
  Screen,
  SectionTitle,
  Txt,
} from '../components/ui';
import WeekStrip, { type StripRow } from '../components/WeekStrip';
import { useCachedResource } from '../hooks/useCachedResource';
import { TIMES_OF_DAY, WEEKDAYS } from '../lib/labels';
import { otherProduct } from '../lib/shelf';
import { possibleWeek } from '../lib/week';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';
import { colors, fonts, radius, space, touch } from '../theme';

type Kind = Frequency['kind'];

const TIME_ICONS: Record<TimeOfDay, IconName> = { am: 'sun', pm: 'moon', both: 'both', either: 'either' };

/** − value + with limits, e.g. every 2 to 30 days. */
function Stepper({
  value,
  min,
  max,
  unit,
  onChange,
  label,
}: {
  value: number;
  min: number;
  max: number;
  unit: string;
  onChange: (value: number) => void;
  label: string;
}) {
  return (
    <View style={styles.stepper} accessibilityRole="adjustable" accessibilityLabel={label} accessibilityValue={{ now: value, min, max }}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Fewer"
        disabled={value <= min}
        onPress={() => onChange(Math.max(min, value - 1))}
        style={[styles.stepButton, value <= min && styles.dim]}
      >
        <Txt variant="headline">−</Txt>
      </Pressable>
      <Txt variant="inci" style={styles.stepValue}>{`${value} ${unit}`}</Txt>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="More"
        disabled={value >= max}
        onPress={() => onChange(Math.min(max, value + 1))}
        style={[styles.stepButton, value >= max && styles.dim]}
      >
        <Txt variant="headline">+</Txt>
      </Pressable>
    </View>
  );
}

function Radio({
  label,
  selected,
  onPress,
  children,
  testID,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
  children?: React.ReactNode;
  testID?: string;
}) {
  return (
    <View style={[styles.radio, selected && styles.radioOn]}>
      <Pressable
        accessibilityRole="radio"
        accessibilityState={{ checked: selected }}
        accessibilityLabel={label}
        onPress={onPress}
        style={styles.radioMain}
        testID={testID}
      >
        <View style={[styles.radioDot, selected && styles.radioDotOn]} />
        <Txt variant={selected ? 'callout' : 'body'}>{label}</Txt>
      </Pressable>
      {selected ? children : null}
    </View>
  );
}

export default function ScheduleRuleScreen({ route, navigation }: RootStackScreenProps<'ScheduleRule'>) {
  const { routineId } = route.params;
  const products = useCachedResource('products', api.listProducts);
  const routine = useCachedResource(`routine:${routineId}`, () => api.getRoutine(routineId));
  const conflicts = useCachedResource('conflicts', api.listConflicts);

  const [productId, setProductId] = useState(route.params.productId);
  const [time, setTime] = useState<TimeOfDay>('pm');
  const [kind, setKind] = useState<Kind>('daily');
  const [everyN, setEveryN] = useState(2);
  const [perWeek, setPerWeek] = useState(3);
  const [weekdays, setWeekdays] = useState<number[]>([0, 3]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  // Editing an existing rule: start from its current values once the routine has loaded, and
  // only once, so a background refresh doesn't overwrite what the user has changed since.
  // Setting state during render, behind a guard, is React's pattern for adjusting state to
  // newly arrived data (react.dev/learn/you-might-not-need-an-effect).
  const existing = routine.data?.rules.find((rule) => rule.product_id === productId);
  const [filledIn, setFilledIn] = useState(false);
  if (existing && !filledIn) {
    setFilledIn(true);
    setTime(existing.time_of_day);
    setKind(existing.frequency.kind);
    if (existing.frequency.kind === 'every_n_days') setEveryN(existing.frequency.every_n_days);
    if (existing.frequency.kind === 'times_per_week') setPerWeek(existing.frequency.times_per_week);
    if (existing.frequency.kind === 'weekdays') setWeekdays(existing.frequency.weekdays);
  }

  function frequency(): Frequency {
    switch (kind) {
      case 'daily':
        return { kind };
      case 'every_n_days':
        return { kind, every_n_days: everyN };
      case 'times_per_week':
        return { kind, times_per_week: perWeek };
      case 'weekdays':
        return { kind, weekdays: [...weekdays].sort((a, b) => a - b) };
    }
  }

  async function save() {
    if (!productId) return;
    setError('');
    setSaving(true);
    try {
      await api.setScheduleRule(routineId, productId, { time_of_day: time, frequency: frequency() });
      invalidate(`routine:${routineId}`, 'routines');
      navigation.goBack();
    } catch (caught) {
      // The API checks the numbers (e.g. every 2 to 31 days) and says what's wrong.
      setError(caught instanceof Error ? caught.message : 'Could not save.');
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!productId) return;
    try {
      await api.removeFromRoutine(routineId, productId);
      invalidate(`routine:${routineId}`, 'routines');
      navigation.goBack();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not remove.');
    }
  }

  const product = products.data?.find((p) => p.id === productId);
  const routineName = routine.data?.name ?? 'this routine';

  // The other products in this routine that this one mustn't share a day or session with.
  const apart = productId
    ? (conflicts.data ?? []).flatMap((conflict) => {
        if (!conflict.products.some((p) => p.id === productId)) return [];
        const other = otherProduct(conflict, productId);
        const rule = other ? routine.data?.rules.find((r) => r.product_id === other.id) : undefined;
        return rule ? [{ rule, kind: conflict.kind }] : [];
      })
    : [];

  let rows: StripRow[] = [];
  let fits = true;
  if (productId && product) {
    const items = [
      { key: productId, time, frequency: frequency() },
      ...apart.map(({ rule }) => ({ key: rule.product_id, time: rule.time_of_day, frequency: rule.frequency })),
    ];
    const week = possibleWeek(
      items,
      apart.map(({ rule, kind: clashKind }) => ({ a: productId, b: rule.product_id, kind: clashKind })),
    );
    fits = week.fits;
    rows = [
      { label: product.name.split(' ').pop() ?? product.name, days: week.days[productId] ?? [], look: 'light' },
      ...apart.map(({ rule }) => ({
        label: rule.product_name.split(' ').pop() ?? rule.product_name,
        days: week.days[rule.product_id] ?? [],
        look: 'solid' as const,
        ghost: true,
      })),
    ];
  }

  return (
    <Screen edges={['top', 'bottom']} testID="schedule-rule">
      <View style={styles.header}>
        <View style={styles.flex}>
          <Muted>{existing ? `In ${routineName}` : `Adding to ${routineName}`}</Muted>
          <Heading size="title">{product?.name ?? 'Choose a product'}</Heading>
        </View>
        <IconButton icon="close" label="Close" onPress={() => navigation.goBack()} />
      </View>

      {!route.params.productId ? (
        <>
          <SectionTitle>Product</SectionTitle>
          <ChipRow>
            {products.data?.map((p) => (
              <Chip key={p.id} label={p.name} role="radio" selected={productId === p.id} onPress={() => setProductId(p.id)} />
            ))}
          </ChipRow>
          {products.data?.length === 0 ? <Muted>Add a product to your shelf first.</Muted> : null}
        </>
      ) : null}

      <SectionTitle>Time of day</SectionTitle>
      <View style={styles.times} accessibilityRole="radiogroup">
        {TIMES_OF_DAY.map(({ value, short }) => {
          const on = time === value;
          return (
            <Pressable
              key={value}
              accessibilityRole="radio"
              accessibilityState={{ checked: on }}
              accessibilityLabel={short}
              onPress={() => setTime(value)}
              style={[styles.time, on && styles.timeOn]}
            >
              <Icon name={TIME_ICONS[value]} color={on ? colors.pm : colors.text} />
              <Txt variant="caption" color={on ? colors.pm : colors.text}>
                {short}
              </Txt>
            </Pressable>
          );
        })}
      </View>

      <SectionTitle>How often</SectionTitle>
      <View style={styles.radios} accessibilityRole="radiogroup">
        <Radio label="Every day" selected={kind === 'daily'} onPress={() => setKind('daily')} />
        <Radio
          label={kind === 'every_n_days' && everyN !== 2 ? `Every ${everyN} days` : 'Every other day'}
          selected={kind === 'every_n_days'}
          onPress={() => setKind('every_n_days')}
          testID="freq-every-n-days"
        >
          <Stepper value={everyN} min={2} max={30} unit="d" onChange={setEveryN} label="Every how many days" />
        </Radio>
        <Radio
          label="A number of times a week"
          selected={kind === 'times_per_week'}
          onPress={() => setKind('times_per_week')}
        >
          <Stepper value={perWeek} min={1} max={7} unit="×" onChange={setPerWeek} label="Times a week" />
        </Radio>
        <Radio label="On set weekdays" selected={kind === 'weekdays'} onPress={() => setKind('weekdays')} />
      </View>
      {kind === 'weekdays' ? (
        <ChipRow>
          {WEEKDAYS.map((label, day) => (
            <Chip
              key={label}
              label={label}
              selected={weekdays.includes(day)}
              onPress={() =>
                setWeekdays(weekdays.includes(day) ? weekdays.filter((d) => d !== day) : [...weekdays, day])
              }
            />
          ))}
        </ChipRow>
      ) : null}

      {rows.length ? (
        <Card style={styles.week}>
          <View style={styles.weekTop}>
            <SectionTitle>A possible week</SectionTitle>
            <Muted>{time === 'am' ? 'Mornings' : time === 'pm' ? 'Evenings' : 'Days'}</Muted>
          </View>
          <WeekStrip rows={rows} session={time === 'am' ? 'mornings' : time === 'pm' ? 'evenings' : 'days'} />
          {apart.length ? (
            <View style={styles.weekNote}>
              <Icon name={fits ? 'clash' : 'caution'} size={15} color={fits ? colors.textMuted : colors.caution} />
              <Muted style={styles.flex}>
                {fits
                  ? `Kept apart from ${apart.map(({ rule }) => rule.product_name).join(' and ')}. This is one possible week, not a plan.`
                  : `Can’t be kept apart from ${apart.map(({ rule }) => rule.product_name).join(' and ')} at this frequency. Try fewer days.`}
              </Muted>
            </View>
          ) : null}
        </Card>
      ) : null}

      <ErrorText>{error}</ErrorText>
      <Button
        title={existing ? 'Save' : `Add to ${routineName}`}
        testID="rule-save"
        onPress={save}
        loading={saving}
        disabled={!productId || (kind === 'weekdays' && weekdays.length === 0)}
      />
      {existing ? <Button title="Remove from this routine" variant="danger" onPress={remove} /> : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', marginTop: space.xs },
  times: { flexDirection: 'row', gap: 6 },
  time: {
    flex: 1,
    minHeight: 64,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.lineStrong,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 4,
    padding: 4,
  },
  timeOn: { backgroundColor: colors.pmSoft, borderWidth: 2, borderColor: colors.pm },
  radios: { gap: 6 },
  radio: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: 50,
    paddingHorizontal: space.sm,
    borderRadius: 14,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.line,
  },
  radioOn: { borderWidth: 2, borderColor: colors.primary },
  radioMain: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 50 },
  radioDot: { width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: colors.radioRing },
  radioDotOn: { borderWidth: 6, borderColor: colors.primary },
  stepper: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  stepButton: {
    width: touch.min,
    height: 36,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: colors.lineStrong,
    backgroundColor: colors.bg,
    alignItems: 'center',
    justifyContent: 'center',
  },
  stepValue: { width: 44, textAlign: 'center', fontFamily: fonts.mono },
  dim: { opacity: 0.4 },
  week: { gap: space.xs },
  weekTop: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  weekNote: { flexDirection: 'row', gap: 6, alignItems: 'flex-start' },
  flex: { flex: 1 },
});
