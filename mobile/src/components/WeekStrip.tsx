// The week strip: Monday to Sunday, one row per product, so "every other day" becomes a
// picture. The first product is solid, the second light with an outline; a "ghost" row is a
// product shown only for comparison. Screen readers get a sentence per row instead.

import { StyleSheet, View } from 'react-native';

import { WEEKDAYS } from '../lib/labels';
import { colors } from '../theme';
import { Txt } from './ui';

export type StripRow = { label: string; days: boolean[]; look: 'solid' | 'light'; ghost?: boolean };

const LETTERS = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

function spoken(row: StripRow, session: string): string {
  const days = row.days.flatMap((on, day) => (on ? [WEEKDAYS[day]] : []));
  return `${row.label}: ${days.length ? days.join(', ') : 'no days'} ${session}`;
}

export default function WeekStrip({ rows, session = 'evenings' }: { rows: StripRow[]; session?: string }) {
  return (
    <View
      accessible
      accessibilityRole="image"
      accessibilityLabel={rows.map((row) => spoken(row, session)).join('. ')}
      style={styles.strip}
    >
      <View style={styles.line}>
        <View style={styles.label} />
        {LETTERS.map((letter, day) => (
          <Txt key={day} variant="caption" color={colors.textMuted} center style={styles.cell}>
            {letter}
          </Txt>
        ))}
      </View>
      {rows.map((row) => (
        <View key={row.label} style={[styles.line, row.ghost && styles.ghost]}>
          <Txt variant="caption" color={colors.textMuted} numberOfLines={1} style={styles.label}>
            {row.label}
          </Txt>
          {row.days.map((on, day) => (
            <View
              key={day}
              style={[styles.cell, styles.block, on && (row.look === 'solid' ? styles.solid : styles.light)]}
            />
          ))}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  strip: { gap: 4 },
  line: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  label: { width: 44 },
  cell: { flex: 1 },
  block: { height: 22, borderRadius: 7, backgroundColor: colors.skeleton },
  solid: { backgroundColor: colors.pm },
  light: { backgroundColor: colors.pmLight, borderWidth: 2, borderColor: colors.pm },
  ghost: { opacity: 0.55 },
});
