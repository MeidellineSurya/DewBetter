// Edit the skin profile and the avoid list. Saving re-checks every scan and product.

import { useState } from 'react';

import * as api from '../api/endpoints';
import { AvoidEditor, draftFrom, type ProfileDraft, saveProfile, SkinQuestions } from '../components/ProfileFields';
import { Button, ErrorText, Heading, Muted, Screen, SectionTitle, TopBar } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import type { RootStackScreenProps } from '../navigation/types';

export default function EditProfileScreen({ navigation }: RootStackScreenProps<'EditProfile'>) {
  const profile = useCachedResource('profile', api.getProfile);
  const [draft, setDraft] = useState<ProfileDraft | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  // Start from the saved profile once it has loaded.
  const current = draft ?? (profile.data ? draftFrom(profile.data) : null);
  const matches = new Map(profile.data?.avoided_ingredients.map((item) => [item.name, item.match]) ?? []);

  async function save() {
    if (!current) return;
    setError('');
    setSaving(true);
    try {
      await saveProfile(current);
      navigation.goBack();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <Screen>
      <TopBar onBack={() => navigation.goBack()} />
      <Heading>Your profile</Heading>
      {current ? (
        <>
          <SkinQuestions draft={current} onChange={setDraft} />
          <SectionTitle>Ingredients you avoid</SectionTitle>
          <AvoidEditor draft={current} onChange={setDraft} matches={matches} />
          <ErrorText>{error}</ErrorText>
          <Button title="Save profile" onPress={save} loading={saving} testID="profile-submit" />
        </>
      ) : (
        <Muted>Loading your profile…</Muted>
      )}
    </Screen>
  );
}
