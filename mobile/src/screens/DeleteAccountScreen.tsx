// Deleting the account (DECISION_LOG.md D-060). It says what goes, asks for the password again,
// and, with a DewBetter calendar in Google, what to do with it: afterwards DewBetter can't
// change anything there. Removing is the default here, unlike disconnecting, because the
// person is asking for their data to go.

import { useState } from 'react';
import { Alert, Pressable, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import { useAuth } from '../auth/AuthContext';
import { Button, ErrorText, Heading, Muted, Screen, TextField, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import type { RootStackScreenProps } from '../navigation/types';
import { colors, radius, space } from '../theme';

function Choice({ title, body, selected, onPress, testID }: { title: string; body: string; selected: boolean; onPress: () => void; testID: string }) {
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ checked: selected }}
      accessibilityLabel={`${title}. ${body}`}
      onPress={onPress}
      testID={testID}
      style={[styles.choice, selected && styles.choiceOn]}
    >
      <View style={[styles.dot, selected && styles.dotOn]} />
      <View style={styles.flex}>
        <Txt variant="callout">{title}</Txt>
        <Muted>{body}</Muted>
      </View>
    </Pressable>
  );
}

export default function DeleteAccountScreen({ navigation }: RootStackScreenProps<'DeleteAccount'>) {
  const { signOut } = useAuth();
  const calendar = useCachedResource('calendar', api.getCalendar);
  const [password, setPassword] = useState('');
  const [remove, setRemove] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const canRemove = calendar.data?.google === 'connected' && calendar.data.has_calendar;
  const leftInGoogle = calendar.data?.has_calendar ?? false;

  async function deleteEverything() {
    setError('');
    setBusy(true);
    try {
      const result = await api.deleteAccount(password, canRemove && remove);
      if (leftInGoogle && !result.google_calendar_removed) {
        Alert.alert(
          'Your account is deleted',
          'The DewBetter calendar is still in your Google Calendar. You can remove it there.',
        );
      }
      await signOut(); // back to the welcome screen, with this phone's copy cleared
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not delete the account.');
      setBusy(false);
    }
  }

  return (
    <Screen edges={['top', 'bottom']} contentStyle={styles.content} testID="delete-account">
      <Heading size="title">Delete your account?</Heading>
      <Txt variant="body">
        Your skin profile, products, routines, scans and plans are deleted from DewBetter, and can’t be brought back. Download a
        copy first if you want one.
      </Txt>
      {canRemove ? (
        <View accessibilityRole="radiogroup" style={styles.choices}>
          <Choice
            title="Remove the DewBetter calendar from Google"
            body="Deletes it and its events. Your other calendars aren’t touched."
            selected={remove}
            onPress={() => setRemove(true)}
            testID="delete-remove-calendar"
          />
          <Choice
            title="Keep it in Google Calendar"
            body="Its events stay, but nothing updates them."
            selected={!remove}
            onPress={() => setRemove(false)}
            testID="delete-keep-calendar"
          />
        </View>
      ) : null}
      <TextField
        label="Your password"
        hint="To make sure it’s you."
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        autoCapitalize="none"
        autoComplete="current-password"
        textContentType="password"
        returnKeyType="done"
        testID="delete-password"
      />
      <ErrorText>{error}</ErrorText>
      <Button
        title="Delete my account"
        variant="danger"
        onPress={deleteEverything}
        loading={busy}
        disabled={!password}
        testID="delete-confirm"
      />
      <Button title="Cancel" variant="secondary" onPress={() => navigation.goBack()} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { paddingTop: space.xl },
  flex: { flex: 1 },
  choices: { gap: space.xs },
  choice: {
    flexDirection: 'row',
    gap: space.sm,
    alignItems: 'flex-start',
    padding: space.sm,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.surface,
  },
  choiceOn: { borderWidth: 2, borderColor: colors.avoid },
  dot: { width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: colors.radioRing, marginTop: 1 },
  dotOn: { borderWidth: 6, borderColor: colors.avoid },
});
