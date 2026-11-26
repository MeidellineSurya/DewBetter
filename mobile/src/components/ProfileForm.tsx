// The skin profile form, used by onboarding and by the Profile tab.

import { useState } from 'react';
import { Pressable, StyleSheet, Switch, Text, View } from 'react-native';

import * as api from '../api/endpoints';
import type { AvoidedIngredientIn, ProfileOut, SkinConcern, SkinType } from '../api/types';
import { matchLabel, SKIN_CONCERNS, SKIN_TYPES } from '../lib/labels';
import { invalidate, writeCache } from '../storage/cache';
import { colors, space, type } from '../theme';
import { Button, Card, Chip, ChipRow, ErrorText, Muted, SectionTitle, TextField } from './ui';

type Props = {
  initial?: ProfileOut;
  submitTitle: string;
  onSaved?: () => void;
};

export default function ProfileForm({ initial, submitTitle, onSaved }: Props) {
  const [skinType, setSkinType] = useState<SkinType | null>(initial?.skin_type ?? null);
  const [sensitive, setSensitive] = useState(initial?.is_sensitive ?? false);
  const [concerns, setConcerns] = useState<SkinConcern[]>(initial?.concerns ?? []);
  const [avoided, setAvoided] = useState<AvoidedIngredientIn[]>(
    initial?.avoided_ingredients.map(({ name, reason }) => ({ name, reason })) ?? [],
  );
  const [newName, setNewName] = useState('');
  const [newReason, setNewReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  function toggleConcern(concern: SkinConcern) {
    setConcerns((current) =>
      current.includes(concern) ? current.filter((c) => c !== concern) : [...current, concern],
    );
  }

  function addAvoided() {
    const name = newName.trim();
    if (!name || avoided.some((a) => a.name.toLowerCase() === name.toLowerCase())) return;
    setAvoided([...avoided, { name, reason: newReason.trim() || null }]);
    setNewName('');
    setNewReason('');
  }

  async function save() {
    setError('');
    setSaving(true);
    try {
      const saved = await api.putProfile({
        skin_type: skinType,
        is_sensitive: sensitive,
        concerns,
        avoided_ingredients: avoided,
      });
      await writeCache('profile', saved);
      // Flags on every scan and product depend on the profile.
      invalidate('profile', 'scan:', 'product-analysis:');
      onSaved?.();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save.');
    } finally {
      setSaving(false);
    }
  }

  // After saving, the API says which avoided names it recognized; show that next to each.
  const matched = new Map(initial?.avoided_ingredients.map((a) => [a.name, a.match]) ?? []);

  return (
    <View style={styles.form}>
      <SectionTitle>Skin type</SectionTitle>
      <ChipRow>
        {SKIN_TYPES.map(({ value, label }) => (
          <Chip
            key={value}
            label={label}
            selected={skinType === value}
            onPress={() => setSkinType(skinType === value ? null : value)}
          />
        ))}
      </ChipRow>
      <Muted>Not sure? Leave it unselected.</Muted>

      <Card style={styles.switchRow}>
        <View style={styles.switchText}>
          <Text style={styles.label}>Sensitive skin</Text>
          <Muted>Products often sting, burn or redden your skin.</Muted>
        </View>
        <Switch
          value={sensitive}
          onValueChange={setSensitive}
          trackColor={{ true: colors.primary }}
          accessibilityLabel="Sensitive skin"
          testID="sensitive-switch"
        />
      </Card>

      <SectionTitle>Concerns</SectionTitle>
      <ChipRow>
        {SKIN_CONCERNS.map(({ value, label }) => (
          <Chip
            key={value}
            label={label}
            selected={concerns.includes(value)}
            onPress={() => toggleConcern(value)}
          />
        ))}
      </ChipRow>

      <SectionTitle>Ingredients you avoid</SectionTitle>
      {avoided.map((item) => {
        const match = matched.get(item.name);
        return (
          <Card key={item.name} style={styles.avoidedRow}>
            <View style={styles.switchText}>
              <Text style={styles.label}>{item.name}</Text>
              {item.reason ? <Muted>{item.reason}</Muted> : null}
              {match !== undefined ? <Muted>Recognized as: {matchLabel(match).text}</Muted> : null}
            </View>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Remove ${item.name}`}
              onPress={() => setAvoided(avoided.filter((a) => a !== item))}
            >
              <Text style={styles.remove}>Remove</Text>
            </Pressable>
          </Card>
        );
      })}
      <TextField label="Ingredient" testID="avoided-name" value={newName} onChangeText={setNewName} placeholder="e.g. Fragrance" />
      <TextField
        label="Why (optional)"
        value={newReason}
        onChangeText={setNewReason}
        placeholder="e.g. Makes my skin itch"
      />
      <Button title="Add to the list" variant="secondary" onPress={addAvoided} disabled={!newName.trim()} />

      <ErrorText>{error}</ErrorText>
      <Button title={submitTitle} onPress={save} loading={saving} testID="profile-submit" />
    </View>
  );
}

const styles = StyleSheet.create({
  form: { gap: space.md },
  switchRow: { flexDirection: 'row', alignItems: 'center' },
  switchText: { flex: 1, gap: 2 },
  label: { fontSize: type.body, fontWeight: '600', color: colors.text },
  avoidedRow: { flexDirection: 'row', alignItems: 'center' },
  remove: { color: colors.warning, fontWeight: '600' },
});
