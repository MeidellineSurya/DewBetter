// Disconnecting asks first what happens to the DewBetter calendar, because afterwards DewBetter
// can't change anything in Google. Keeping is the calm default; removing uses the danger style.

import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import { Button, ErrorText, Heading, Muted, Screen, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';
import { colors, radius, space } from '../theme';

function Choice({
  title,
  body,
  selected,
  danger = false,
  onPress,
  testID,
}: {
  title: string;
  body: string;
  selected: boolean;
  danger?: boolean;
  onPress: () => void;
  testID: string;
}) {
  const color = danger ? colors.avoid : colors.primary;
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ checked: selected }}
      accessibilityLabel={`${title}. ${body}`}
      onPress={onPress}
      testID={testID}
      style={[styles.choice, selected && { borderWidth: 2, borderColor: color }]}
    >
      <View style={[styles.dot, selected && { borderWidth: 6, borderColor: color }]} />
      <View style={styles.flex}>
        <Txt variant="callout" color={danger ? colors.avoid : colors.text}>
          {title}
        </Txt>
        <Muted>{body}</Muted>
      </View>
    </Pressable>
  );
}

export default function DisconnectGoogleScreen({ navigation }: RootStackScreenProps<'DisconnectGoogle'>) {
  const calendar = useCachedResource('calendar', api.getCalendar);
  const [remove, setRemove] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  // With nothing in Google, or no access left, there's nothing to choose.
  const canRemove = calendar.data?.google === 'connected' && calendar.data.has_calendar;

  async function disconnect() {
    setError('');
    setBusy(true);
    try {
      await api.disconnectGoogle(remove);
      invalidate('calendar');
      navigation.goBack();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not disconnect.');
      invalidate('calendar');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen edges={['top', 'bottom']} contentStyle={styles.content} testID="disconnect-google">
      <Heading size="title">Disconnect Google Calendar?</Heading>
      <Txt variant="body">
        {canRemove
          ? 'Choose what happens to the DewBetter calendar first. Once we’re disconnected, we can’t change anything in Google. Your plan stays in DewBetter either way.'
          : 'Your plan stays in DewBetter.'}
      </Txt>
      {canRemove ? (
        <View accessibilityRole="radiogroup" style={styles.choices}>
          <Choice
            title="Keep it in Google Calendar"
            body="Its events stay, but stop updating."
            selected={!remove}
            onPress={() => setRemove(false)}
            testID="keep-calendar"
          />
          <Choice
            title="Remove it from Google Calendar"
            body="Deletes the DewBetter calendar and all its events. Your other calendars aren’t touched."
            selected={remove}
            danger
            onPress={() => setRemove(true)}
            testID="remove-calendar"
          />
        </View>
      ) : null}
      <ErrorText>{error}</ErrorText>
      <Button title="Disconnect" variant="danger" onPress={disconnect} loading={busy} testID="disconnect-confirm" />
      <Button title="Cancel" variant="secondary" onPress={() => navigation.goBack()} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { paddingTop: space.xl },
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
  dot: { width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: colors.radioRing, marginTop: 1 },
  flex: { flex: 1, gap: 2 },
});
