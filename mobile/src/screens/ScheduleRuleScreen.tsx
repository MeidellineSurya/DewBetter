// When a product is used in a routine: time of day and how often. Also adds products to routines.

import { useState } from 'react';

import * as api from '../api/endpoints';
import type { Frequency, TimeOfDay } from '../api/types';
import {
  Button,
  Chip,
  ChipRow,
  ErrorText,
  Muted,
  Screen,
  SectionTitle,
  TextField,
} from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { TIMES_OF_DAY, WEEKDAYS } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';

type Kind = Frequency['kind'];

const KINDS: { value: Kind; label: string }[] = [
  { value: 'daily', label: 'Every day' },
  { value: 'every_n_days', label: 'Every few days' },
  { value: 'times_per_week', label: 'Times a week' },
  { value: 'weekdays', label: 'Set days' },
];

export default function ScheduleRuleScreen({ route, navigation }: RootStackScreenProps<'ScheduleRule'>) {
  const { routineId } = route.params;
  const products = useCachedResource('products', api.listProducts);
  const routine = useCachedResource(`routine:${routineId}`, () => api.getRoutine(routineId));

  const [productId, setProductId] = useState(route.params.productId);
  const [time, setTime] = useState<TimeOfDay>('pm');
  const [kind, setKind] = useState<Kind>('daily');
  const [everyN, setEveryN] = useState('2');
  const [perWeek, setPerWeek] = useState('3');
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
    if (existing.frequency.kind === 'every_n_days') setEveryN(String(existing.frequency.every_n_days));
    if (existing.frequency.kind === 'times_per_week') setPerWeek(String(existing.frequency.times_per_week));
    if (existing.frequency.kind === 'weekdays') setWeekdays(existing.frequency.weekdays);
  }

  function frequency(): Frequency {
    switch (kind) {
      case 'daily':
        return { kind };
      case 'every_n_days':
        return { kind, every_n_days: Number(everyN) };
      case 'times_per_week':
        return { kind, times_per_week: Number(perWeek) };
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
      // The API checks the numbers (e.g. every 2 to 30 days) and says what's wrong.
      setError(caught instanceof Error ? caught.message : 'Could not save.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <Screen>
      <SectionTitle>Product</SectionTitle>
      {route.params.productId ? (
        <Muted>{products.data?.find((p) => p.id === productId)?.name ?? 'This product'}</Muted>
      ) : (
        <ChipRow>
          {products.data?.map((product) => (
            <Chip
              key={product.id}
              label={product.name}
              selected={productId === product.id}
              onPress={() => setProductId(product.id)}
            />
          ))}
        </ChipRow>
      )}
      {products.data?.length === 0 ? <Muted>Add a product on the Products tab first.</Muted> : null}

      <SectionTitle>When</SectionTitle>
      <ChipRow>
        {TIMES_OF_DAY.map(({ value, label }) => (
          <Chip key={value} label={label} selected={time === value} onPress={() => setTime(value)} />
        ))}
      </ChipRow>

      <SectionTitle>How often</SectionTitle>
      <ChipRow>
        {KINDS.map(({ value, label }) => (
          <Chip key={value} label={label} selected={kind === value} onPress={() => setKind(value)} />
        ))}
      </ChipRow>
      {kind === 'every_n_days' ? (
        <TextField label="Every how many days?" value={everyN} onChangeText={setEveryN} keyboardType="number-pad" help="2 means every other day." />
      ) : null}
      {kind === 'times_per_week' ? (
        <TextField label="How many times a week?" value={perWeek} onChangeText={setPerWeek} keyboardType="number-pad" />
      ) : null}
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

      <ErrorText>{error}</ErrorText>
      <Button title="Save" testID="rule-save" onPress={save} loading={saving} disabled={!productId} />
    </Screen>
  );
}
