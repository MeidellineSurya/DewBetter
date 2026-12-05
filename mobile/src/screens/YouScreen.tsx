// The You tab: the profile lens every scan is read through, the answers behind it, the avoid
// list, the Google Calendar connection, and the account.

import { useState } from 'react';
import { Alert, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import { useAuth } from '../auth/AuthContext';
import Icon from '../components/Icon';
import LensCard from '../components/Lens';
import OfflineNotice from '../components/OfflineNotice';
import { Card, ErrorText, Heading, ListRow, Muted, Pill, Screen, SectionTitle } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { shareExport } from '../lib/account';
import { SKIN_CONCERNS, SKIN_TYPES } from '../lib/labels';
import type { GoogleState } from '../api/types';
import type { MainTabScreenProps } from '../navigation/types';
import { colors } from '../theme';

const GOOGLE_STATUS: Record<GoogleState, string> = {
  unavailable: 'Not available',
  not_connected: 'Not connected',
  connected: 'Connected',
  needs_reconnect: 'Needs reconnecting',
};

export default function YouScreen({ navigation }: MainTabScreenProps<'You'>) {
  const { signOut } = useAuth();
  const profile = useCachedResource('profile', api.getProfile);
  const calendar = useCachedResource('calendar', api.getCalendar);
  const data = profile.data;
  const edit = () => navigation.navigate('EditProfile');

  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');

  async function downloadCopy() {
    setExportError('');
    setExporting(true);
    try {
      await shareExport();
    } catch (caught) {
      setExportError(caught instanceof Error ? caught.message : 'Could not prepare your copy.');
    } finally {
      setExporting(false);
    }
  }

  function confirmSignOut() {
    Alert.alert('Sign out?', 'Your shelf and routines stay saved in your account.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Sign out', style: 'destructive', onPress: signOut },
    ]);
  }

  const skinType = SKIN_TYPES.find((option) => option.value === data?.skin_type)?.label ?? 'Not set';
  const concerns = SKIN_CONCERNS.filter((option) => data?.concerns.includes(option.value))
    .map((option) => option.label)
    .join(', ');

  return (
    <Screen onRefresh={() => Promise.all([profile.refresh(), calendar.refresh()])} testID="you">
      <Heading>You</Heading>
      <OfflineNotice offline={profile.offline} savedAt={profile.savedAt} />
      {data ? <LensCard profile={data} note="Change anything and your scans and shelf are re-checked." /> : null}

      <Card style={styles.group}>
        <ListRow grouped title="Skin type" trailing={<Muted>{skinType}</Muted>} onPress={edit} testID="you-skin-type" />
        <ListRow grouped title="Sensitive skin" trailing={<Muted>{data?.is_sensitive ? 'Yes' : 'No'}</Muted>} onPress={edit} />
        <ListRow grouped title="Concerns" trailing={<Muted>{concerns || 'None'}</Muted>} onPress={edit} />
      </Card>

      <SectionTitle>Ingredients you avoid</SectionTitle>
      <Card style={styles.group}>
        {data?.avoided_ingredients.map((item) => (
          <ListRow
            key={item.name}
            grouped
            title={item.name}
            subtitle={item.reason ? `“${item.reason}”` : undefined}
            leading={<Pill tone="avoid" icon="avoid" />}
            onPress={edit}
          />
        ))}
        <ListRow grouped title="Add an ingredient" leading={<Icon name="plus" color={colors.primary} />} onPress={edit} chevron={false} />
      </Card>

      <Card style={styles.group}>
        <ListRow
          grouped
          title="Google Calendar"
          leading={<Icon name="calendar" />}
          trailing={<Muted>{calendar.data ? GOOGLE_STATUS[calendar.data.google] : ''}</Muted>}
          onPress={() => navigation.navigate('GoogleCalendar')}
          testID="you-google-calendar"
        />
        <ListRow grouped danger title="Sign out" leading={<Icon name="signOut" color={colors.avoid} />} onPress={confirmSignOut} chevron={false} testID="sign-out" />
      </Card>

      <SectionTitle>Your data</SectionTitle>
      <Card style={styles.group}>
        <ListRow
          grouped
          title={exporting ? 'Preparing your copy…' : 'Download a copy of your data'}
          subtitle="Everything DewBetter holds about you, as one file"
          leading={<Icon name="down" />}
          onPress={exporting ? undefined : downloadCopy}
          chevron={false}
          testID="you-export"
        />
        <ListRow
          grouped
          danger
          title="Delete account"
          leading={<Icon name="trash" color={colors.avoid} />}
          onPress={() => navigation.navigate('DeleteAccount')}
          testID="you-delete-account"
        />
      </Card>
      <ErrorText>{exportError}</ErrorText>
      <View>
        <Muted>DewBetter explains ingredients using cited sources. It isn’t medical advice.</Muted>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  group: { paddingVertical: 2, gap: 0 },
});
