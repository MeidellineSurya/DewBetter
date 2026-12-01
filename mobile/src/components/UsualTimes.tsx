// When someone's morning and evening routines usually happen, in quarter-hour steps, and the
// time zone those times are in. Saved as they change.

import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import type { CalendarPreferences } from '../api/types';
import { phoneTimeZone, shiftTime, timeLabel } from '../lib/times';
import { colors, fonts, space, touch } from '../theme';
import Icon, { type IconName } from './Icon';
import { Card, ErrorText, LinkButton, Muted, Txt } from './ui';

const STEP_MINUTES = 15;

function TimeRow({
  label,
  icon,
  color,
  time,
  disabled,
  onChange,
}: {
  label: string;
  icon: IconName;
  color: string;
  time: string;
  disabled: boolean;
  onChange: (time: string) => void;
}) {
  const button = (sign: string, spoken: string, by: number) => (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${label} ${spoken}`}
      disabled={disabled}
      onPress={() => onChange(shiftTime(time, by))}
      style={({ pressed }) => [styles.step, (pressed || disabled) && styles.dim]}
      testID={`${label.toLowerCase()}-${spoken}`}
    >
      <Txt variant="headline">{sign}</Txt>
    </Pressable>
  );
  return (
    <View style={styles.row}>
      <Icon name={icon} color={color} />
      <Txt variant="callout" style={styles.flex}>
        {label}
      </Txt>
      {button('−', 'earlier', -STEP_MINUTES)}
      <Txt variant="inci" style={styles.time} accessibilityLiveRegion="polite" testID={`${label.toLowerCase()}-time`}>
        {timeLabel(time)}
      </Txt>
      {button('+', 'later', STEP_MINUTES)}
    </View>
  );
}

export default function UsualTimes({
  preferences,
  onSave,
}: {
  preferences: CalendarPreferences;
  onSave: (preferences: CalendarPreferences & { time_zone: string }) => Promise<void>;
}) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const zone = preferences.time_zone ?? phoneTimeZone();

  async function save(changes: Partial<CalendarPreferences>) {
    setError('');
    setSaving(true);
    try {
      await onSave({ ...preferences, time_zone: zone, ...changes } as CalendarPreferences & { time_zone: string });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card style={styles.card}>
      <TimeRow
        label="Morning"
        icon="sun"
        color={colors.am}
        time={preferences.morning_time}
        disabled={saving}
        onChange={(morning_time) => save({ morning_time })}
      />
      <TimeRow
        label="Evening"
        icon="moon"
        color={colors.pm}
        time={preferences.evening_time}
        disabled={saving}
        onChange={(evening_time) => save({ evening_time })}
      />
      <Muted>{`Time zone: ${zone.replace(/_/g, ' ')}`}</Muted>
      {zone !== phoneTimeZone() ? (
        <LinkButton
          title={`Use this phone’s: ${phoneTimeZone().replace(/_/g, ' ')}`}
          onPress={() => save({ time_zone: phoneTimeZone() })}
        />
      ) : null}
      <ErrorText>{error}</ErrorText>
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { gap: space.xs },
  row: { flexDirection: 'row', alignItems: 'center', gap: 10, minHeight: touch.min },
  flex: { flex: 1 },
  step: {
    width: touch.min,
    height: touch.min,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.lineStrong,
    alignItems: 'center',
    justifyContent: 'center',
  },
  dim: { opacity: 0.5 },
  time: { width: 52, textAlign: 'center', fontFamily: fonts.mono, fontSize: 15, lineHeight: 20 },
});
