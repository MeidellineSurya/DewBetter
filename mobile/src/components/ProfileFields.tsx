// The skin profile's questions, as two controlled pieces: the skin questions and the avoid
// list. Onboarding shows them as two steps; You shows them on one edit screen.

import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { AvoidedIngredientIn, MatchOut, ProfileOut, SkinConcern, SkinType } from '../api/types';
import { SKIN_CONCERNS, SKIN_TYPES } from '../lib/labels';
import { invalidate, writeCache } from '../storage/cache';
import { colors, fonts, radius, space } from '../theme';
import Icon from './Icon';
import { Button, Card, Chip, ChipRow, IconButton, Muted, Pill, Segmented, TextField, Txt } from './ui';

export type ProfileDraft = {
  skin_type: SkinType | null;
  is_sensitive: boolean;
  concerns: SkinConcern[];
  avoided_ingredients: AvoidedIngredientIn[];
};

export function draftFrom(profile?: ProfileOut): ProfileDraft {
  return {
    skin_type: profile?.skin_type ?? null,
    is_sensitive: profile?.is_sensitive ?? false,
    concerns: profile?.concerns ?? [],
    avoided_ingredients: profile?.avoided_ingredients.map(({ name, reason }) => ({ name, reason })) ?? [],
  };
}

/** Save the profile, then re-check everything that depends on it. */
export async function saveProfile(draft: ProfileDraft): Promise<ProfileOut> {
  const saved = await api.putProfile(draft);
  await writeCache('profile', saved);
  // Flags on every scan and product depend on the profile.
  invalidate('profile', 'scan:', 'product-analysis:');
  return saved;
}

function Question({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <View style={styles.question}>
      <Txt variant="headline" accessibilityRole="header">
        {title}
        {hint ? <Txt variant="footnote" color={colors.textMuted}>{` · ${hint}`}</Txt> : null}
      </Txt>
      {children}
    </View>
  );
}

/** Skin type, sensitivity and concerns, plus why we ask. */
export function SkinQuestions({ draft, onChange }: { draft: ProfileDraft; onChange: (draft: ProfileDraft) => void }) {
  function toggleConcern(concern: SkinConcern) {
    const concerns = draft.concerns.includes(concern)
      ? draft.concerns.filter((c) => c !== concern)
      : [...draft.concerns, concern];
    onChange({ ...draft, concerns });
  }

  return (
    <View style={styles.questions}>
      <Question title="Skin type">
        <ChipRow>
          {SKIN_TYPES.map(({ value, label }) => (
            <Chip
              key={value}
              label={label}
              role="radio"
              selected={draft.skin_type === value}
              onPress={() => onChange({ ...draft, skin_type: draft.skin_type === value ? null : value })}
            />
          ))}
        </ChipRow>
        <Muted>Not sure? Leave it unselected.</Muted>
      </Question>
      <Question title="Is your skin sensitive?">
        <Segmented
          accessibilityLabel="Is your skin sensitive?"
          options={[
            { value: 'yes', label: 'Yes' },
            { value: 'no', label: 'No' },
          ]}
          value={draft.is_sensitive ? 'yes' : 'no'}
          onChange={(value) => onChange({ ...draft, is_sensitive: value === 'yes' })}
        />
      </Question>
      <Question title="Concerns" hint="pick any">
        <ChipRow>
          {SKIN_CONCERNS.map(({ value, label }) => (
            <Chip key={value} label={label} selected={draft.concerns.includes(value)} onPress={() => toggleConcern(value)} />
          ))}
        </ChipRow>
      </Question>
      <View style={styles.why}>
        <Icon name="info" size={16} color={colors.primary} />
        <Txt variant="footnote" color={colors.textOnTint} style={styles.whyText}>
          <Txt variant="footnote" style={styles.bold}>
            Why we ask:
          </Txt>{' '}
          this tailors the flags on every label you scan, for example a caution about fragrance if your skin is sensitive.
        </Txt>
      </View>
    </View>
  );
}

/**
 * Ingredients the person avoids, each with an optional reason. Once saved, the API says which
 * label names each one also catches ("Fragrance" also matches PARFUM), so people trust the match.
 */
export function AvoidEditor({
  draft,
  onChange,
  matches,
}: {
  draft: ProfileDraft;
  onChange: (draft: ProfileDraft) => void;
  matches?: Map<string, MatchOut | null>;
}) {
  const [name, setName] = useState('');
  const [reason, setReason] = useState('');

  function add() {
    const trimmed = name.trim();
    if (!trimmed || draft.avoided_ingredients.some((a) => a.name.toLowerCase() === trimmed.toLowerCase())) return;
    onChange({ ...draft, avoided_ingredients: [...draft.avoided_ingredients, { name: trimmed, reason: reason.trim() || null }] });
    setName('');
    setReason('');
  }

  function remove(removed: string) {
    onChange({ ...draft, avoided_ingredients: draft.avoided_ingredients.filter((a) => a.name !== removed) });
  }

  return (
    <View style={styles.questions}>
      {draft.avoided_ingredients.map((item) => {
        const match = matches?.get(item.name);
        const alsoMatches = match && match.inci_name.toLowerCase() !== item.name.toLowerCase() ? match.inci_name : null;
        return (
          <Card key={item.name} style={styles.avoidCard}>
            <View style={styles.avoidTop}>
              <Pill tone="avoid" icon="avoid">
                Avoid
              </Pill>
              <Txt variant="headline" style={styles.avoidName}>
                {item.name}
              </Txt>
              <IconButton icon="close" label={`Remove ${item.name}`} color={colors.textMuted} onPress={() => remove(item.name)} />
            </View>
            {item.reason ? <Txt variant="footnote">{`“${item.reason}”`}</Txt> : null}
            {alsoMatches ? (
              <Muted>
                Also matches on labels: <Txt variant="inci" color={colors.textMuted}>{alsoMatches}</Txt>
              </Muted>
            ) : null}
          </Card>
        );
      })}
      <TextField
        label="Add an ingredient"
        testID="avoided-name"
        value={name}
        onChangeText={setName}
        placeholder="e.g. Alcohol denat."
        autoCapitalize="words"
      />
      <TextField
        label="Reason"
        hint="(optional, just for you)"
        testID="avoided-reason"
        value={reason}
        onChangeText={setReason}
        placeholder="e.g. Dries me out"
        onSubmitEditing={add}
      />
      <Button title="Add to the list" variant="secondary" icon="plus" onPress={add} disabled={!name.trim()} testID="avoided-add" />
    </View>
  );
}

const styles = StyleSheet.create({
  questions: { gap: space.md },
  question: { gap: space.xs },
  why: {
    flexDirection: 'row',
    gap: space.xs,
    alignItems: 'flex-start',
    backgroundColor: colors.sandSoft,
    borderRadius: 14,
    paddingVertical: 10,
    paddingHorizontal: space.sm,
  },
  whyText: { flex: 1 },
  bold: { fontFamily: fonts.bold },
  avoidCard: { gap: 6, borderRadius: radius.lg },
  avoidTop: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  avoidName: { flex: 1 },
});
