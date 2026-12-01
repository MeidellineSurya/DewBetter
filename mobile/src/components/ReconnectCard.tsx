// On Today, when Google has ended access: a calm card, not an error, because nothing is lost.
// "Not now" hides it for a day; the status on You → Google Calendar can't be hidden.

import { useEffect, useState } from 'react';
import { LayoutAnimation, Pressable, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import { useCachedResource } from '../hooks/useCachedResource';
import { useGoogleConnect } from '../hooks/useGoogleConnect';
import { readCache, writeCache } from '../storage/cache';
import { colors, space, touch } from '../theme';
import Icon from './Icon';
import { Button, Card, ErrorText, Muted, Txt } from './ui';

const SNOOZE_KEY = 'google-reconnect-snoozed';
const SNOOZE_MS = 24 * 60 * 60 * 1000;

export default function ReconnectCard() {
  const calendar = useCachedResource('calendar', api.getCalendar);
  const { connect, connecting, message } = useGoogleConnect();
  // Hidden until we know it isn't snoozed, so it never flashes up and away.
  const [snoozed, setSnoozed] = useState(true);
  const [why, setWhy] = useState(false);

  useEffect(() => {
    readCache<true>(SNOOZE_KEY)
      .then((saved) => setSnoozed(saved !== null && Date.now() - saved.savedAt < SNOOZE_MS))
      .catch(() => setSnoozed(false));
  }, []);

  if (calendar.data?.google !== 'needs_reconnect' || snoozed) return null;
  return (
    <Card tone="ok" testID="reconnect-card">
      <View style={styles.title}>
        <Icon name="refresh" color={colors.primary} />
        <Txt variant="headline" style={styles.flex}>
          Reconnect Google Calendar
        </Txt>
      </View>
      <Txt variant="footnote" color={colors.textOnTint}>
        Changes to your plan won’t reach Google Calendar until you reconnect. Your plan is safe here, and Today keeps
        working.
      </Txt>
      <ErrorText>{message}</ErrorText>
      <View style={styles.actions}>
        <Button title="Reconnect" size="sm" onPress={connect} loading={connecting} style={styles.flex} />
        <Button
          title="Not now"
          size="sm"
          variant="secondary"
          onPress={() => {
            setSnoozed(true);
            writeCache(SNOOZE_KEY, true);
          }}
          style={styles.flex}
          testID="reconnect-later"
        />
      </View>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: why }}
        onPress={() => {
          LayoutAnimation.configureNext(LayoutAnimation.Presets.easeInEaseOut);
          setWhy(!why);
        }}
        style={styles.why}
      >
        <Icon name={why ? 'up' : 'down'} size={15} color={colors.textMuted} />
        <Muted>Why does this happen?</Muted>
      </Pressable>
      {why ? (
        <Muted>
          While DewBetter is in testing, Google ends its access after 7 days. It also ends if you remove DewBetter in
          your Google Account, or after six months without use.
        </Muted>
      ) : null}
    </Card>
  );
}

const styles = StyleSheet.create({
  title: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  actions: { flexDirection: 'row', gap: space.xs },
  flex: { flex: 1 },
  why: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: touch.min },
});
