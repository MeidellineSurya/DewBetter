// The Profile tab: edit the skin profile, or sign out.

import { useState } from 'react';

import { getProfile } from '../api/endpoints';
import { useAuth } from '../auth/AuthContext';
import OfflineNotice from '../components/OfflineNotice';
import ProfileForm from '../components/ProfileForm';
import { Banner, Button, Muted, Screen, SectionTitle } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';

export default function ProfileScreen() {
  const { signOut } = useAuth();
  const profile = useCachedResource('profile', getProfile);
  const [saved, setSaved] = useState(false);

  return (
    <Screen onRefresh={profile.refresh}>
      <OfflineNotice offline={profile.offline} savedAt={profile.savedAt} />
      {saved ? <Banner tone="ok">Saved. Your scans and products now use this profile.</Banner> : null}
      {profile.data ? (
        // key: rebuild the form when a fresh copy arrives, so it shows the saved values.
        <ProfileForm
          key={profile.savedAt}
          initial={profile.data}
          submitTitle="Save profile"
          onSaved={() => setSaved(true)}
        />
      ) : (
        <Muted>Loading your profile…</Muted>
      )}
      <SectionTitle>Account</SectionTitle>
      <Button title="Sign out" variant="danger" onPress={signOut} />
    </Screen>
  );
}
