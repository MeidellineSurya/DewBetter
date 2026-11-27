// One ingredient as read from a label, in label order, with how sure the reading is:
//   ok         a solid check and the standard (INCI) name
//   guess      dashed violet with a "?": "Read as GLYCERIN?", and its own Yes / Change
//   confirmed  a guess the person said yes to: settles into a solid check
//   changed    corrected by hand: matched again when the product is saved
//   none       dotted: "Not recognized"

import { useState } from 'react';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';

import type { EntryOut, FlagOut } from '../api/types';
import { titleCase } from '../lib/labels';
import type { EntryState } from '../lib/results';
import { colors, fonts, radius, space, touch } from '../theme';
import { levelOf } from './flags';
import Icon from './Icon';
import { Pill, Txt } from './ui';

type Props = {
  entry: EntryOut;
  state: EntryState;
  flags: FlagOut[]; // the flags this ingredient triggered
  changedTo?: string;
  onConfirm?: () => void;
  onChange?: (name: string) => void;
  onOpen?: () => void; // a recognised ingredient opens its detail
};

export default function IngredientRow({ entry, state, flags, changedTo, onConfirm, onChange, onOpen }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(entry.name);
  const number = (
    <Txt variant="inci" color={colors.index} style={styles.number}>
      {entry.position}
    </Txt>
  );

  if (state === 'guess' && entry.match) {
    return (
      <View style={[styles.row, styles.guess]} testID={`guess-${entry.name}`}>
        {number}
        <Icon name="guess" size={16} color={colors.guess} />
        <View style={styles.guessText}>
          {editing ? (
            <TextInput
              value={draft}
              onChangeText={setDraft}
              autoFocus
              returnKeyType="done"
              accessibilityLabel={`Correct ${entry.name}`}
              onSubmitEditing={() => {
                setEditing(false);
                if (draft.trim() && draft.trim() !== entry.name) onChange?.(draft.trim());
              }}
              style={styles.editInput}
            />
          ) : (
            <>
              <Txt variant="body" style={styles.name}>
                {entry.name}
              </Txt>
              <Txt variant="footnote" color={colors.guess} style={styles.guessQuestion}>
                {`Read as ${entry.match.inci_name}?`}
              </Txt>
            </>
          )}
        </View>
        {!editing && onConfirm ? (
          <>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Yes, it's ${entry.match.inci_name}`}
              onPress={onConfirm}
              testID={`guess-yes-${entry.name}`}
              style={({ pressed }) => [styles.yes, pressed && styles.pressed]}
            >
              <Txt variant="callout" color={colors.onPrimary}>
                Yes
              </Txt>
            </Pressable>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Change ${entry.name}`}
              onPress={() => setEditing(true)}
              style={({ pressed }) => [styles.change, pressed && styles.pressed]}
            >
              <Txt variant="callout" color={colors.guess}>
                Change
              </Txt>
            </Pressable>
          </>
        ) : null}
      </View>
    );
  }

  if (state === 'none') {
    return (
      <View style={[styles.row, styles.none]} accessible accessibilityLabel={`${entry.name}: not recognized`}>
        {number}
        <Icon name="unknown" size={16} color={colors.textMuted} />
        <Txt variant="body" color={colors.textMuted} style={styles.name}>
          {entry.name}
        </Txt>
        <Txt variant="footnote" color={colors.textMuted}>
          Not recognized
        </Txt>
      </View>
    );
  }

  if (state === 'changed') {
    return (
      <View style={styles.row} accessible accessibilityLabel={`${entry.name}, changed to ${changedTo}`}>
        {number}
        <Icon name="edit" size={16} color={colors.textMuted} />
        <View style={styles.guessText}>
          <Txt variant="body" style={styles.name}>
            {changedTo}
          </Txt>
          <Txt variant="footnote" color={colors.textMuted}>
            {`Changed from ${entry.name} · checked when you save`}
          </Txt>
        </View>
      </View>
    );
  }

  // Recognised, or a guess the person confirmed.
  const counts = new Map<string, number>();
  for (const flag of flags) counts.set(flag.severity, (counts.get(flag.severity) ?? 0) + 1);
  return (
    <Pressable
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}
      disabled={!onOpen}
      onPress={onOpen}
      accessibilityRole={onOpen ? 'button' : undefined}
      accessibilityLabel={`${entry.name}, recognised as ${entry.match?.inci_name}${flags.length ? `, ${flags.length} flag${flags.length === 1 ? '' : 's'}` : ''}`}
      testID={`ingredient-${entry.name}`}
    >
      {number}
      <Icon name="check" size={16} color={colors.primary} />
      <Txt variant="body" style={styles.name}>
        {state === 'confirmed' && entry.match ? titleCase(entry.match.inci_name) : entry.name}
      </Txt>
      {[...counts].map(([severity, count]) => {
        const level = levelOf(severity as FlagOut['severity']);
        return (
          <Pill key={severity} tone={level.tone} icon={level.icon} size="sm">
            {severity === 'warning' ? undefined : String(count)}
          </Pill>
        );
      })}
      {entry.match ? (
        <Txt variant="inci" color={colors.textMuted} numberOfLines={1} style={styles.inci}>
          {entry.match.inci_name}
        </Txt>
      ) : null}
      {onOpen ? <Icon name="chevron" size={15} color={colors.textMuted} /> : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    minHeight: 46,
    paddingVertical: space.xs,
    paddingHorizontal: space.sm,
    borderRadius: radius.sm,
    backgroundColor: colors.surface,
  },
  guess: {
    flexWrap: 'wrap',
    borderWidth: 1.5,
    borderStyle: 'dashed',
    borderColor: colors.guessLine,
    backgroundColor: colors.guessSoft,
  },
  none: { backgroundColor: colors.sand },
  number: { width: 16 },
  name: { flex: 1, fontSize: 14.5 },
  guessText: { flex: 1, minWidth: 120 },
  guessQuestion: { fontFamily: fonts.semibold },
  inci: { maxWidth: 140 },
  yes: {
    minHeight: touch.min,
    paddingHorizontal: 14,
    borderRadius: radius.pill,
    backgroundColor: colors.guess,
    justifyContent: 'center',
  },
  change: { minHeight: touch.min, paddingHorizontal: space.xs, justifyContent: 'center' },
  editInput: {
    minHeight: touch.min,
    borderRadius: radius.sm,
    borderWidth: 1,
    borderColor: colors.guessLine,
    backgroundColor: colors.surface,
    paddingHorizontal: 10,
    fontFamily: fonts.regular,
    fontSize: 15,
    color: colors.text,
  },
  pressed: { opacity: 0.7 },
});
