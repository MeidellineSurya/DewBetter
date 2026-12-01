// You → Google Calendar: connect, see what's connected, usual times, reconnect or disconnect.
// The connect screen is worded around exactly the two permissions, quoting the names Google's
// own consent screen shows (DECISION_LOG.md D-051).

import { StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { CalendarOut, CalendarPreferences } from '../api/types';
import Icon, { type IconName } from '../components/Icon';
import OfflineNotice from '../components/OfflineNotice';
import UsualTimes from '../components/UsualTimes';
import { Banner, Button, Card, ErrorText, Heading, ListRow, Muted, Screen, SectionTitle, Skeleton, TopBar, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { useGoogleConnect } from '../hooks/useGoogleConnect';
import { shortDate } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { writeCache } from '../storage/cache';
import { colors, space } from '../theme';

function Point({ icon, title, body }: { icon: IconName; title: string; body?: string }) {
  return (
    <View style={styles.point} accessible accessibilityLabel={body ? `${title}. ${body}` : title}>
      <Icon name={icon} color={icon === 'check' ? colors.primary : colors.textMuted} />
      <View style={styles.flex}>
        <Txt variant="callout">{title}</Txt>
        {body ? <Muted>{body}</Muted> : null}
      </View>
    </View>
  );
}

function NotConnected({ connecting, onConnect, onLater }: { connecting: boolean; onConnect: () => void; onLater: () => void }) {
  return (
    <>
      <Heading>Plan around your week</Heading>
      <Txt variant="body">
        We see when you’re busy, not what you’re doing. We only add events to a calendar called DewBetter.
      </Txt>
      <SectionTitle>Google will ask you to allow</SectionTitle>
      <Card style={styles.points}>
        <Point
          icon="check"
          title="“View your availability in your calendars”"
          body="Busy time ranges only: no titles, places or guests."
        />
        <Point
          icon="check"
          title="“Make secondary Google calendars, and see, create, change, and delete events on them”"
          body="Used for one calendar called DewBetter, after you approve a plan. Your other calendars aren’t touched."
        />
      </Card>
      <SectionTitle>DewBetter never</SectionTitle>
      <Card style={styles.points}>
        <Point icon="close" title="Read your event titles, guests or notes" />
        <Point icon="close" title="Change or delete your own events" />
      </Card>
      <Button title="Connect Google Calendar" icon="calendar" onPress={onConnect} loading={connecting} testID="google-connect" />
      <Button title="Not now" variant="ghost" onPress={onLater} />
      <Muted>Optional. Planning your week comes next; connecting now gets it ready.</Muted>
    </>
  );
}

function Facts({ calendar }: { calendar: CalendarOut }) {
  return (
    <Card style={styles.group}>
      <ListRow
        grouped
        title="Calendar"
        trailing={<Muted>{calendar.has_calendar ? 'DewBetter' : 'Made with your first plan'}</Muted>}
      />
      <ListRow
        grouped
        title="Last copied to Google"
        trailing={<Muted>{calendar.last_copied_at ? shortDate(new Date(calendar.last_copied_at)) : 'Nothing yet'}</Muted>}
      />
    </Card>
  );
}

export default function GoogleCalendarScreen({ navigation }: RootStackScreenProps<'GoogleCalendar'>) {
  const calendar = useCachedResource('calendar', api.getCalendar);
  const { connect, connecting, message } = useGoogleConnect();
  const data = calendar.data;

  async function saveTimes(preferences: CalendarPreferences & { time_zone: string }) {
    await writeCache('calendar', await api.setCalendarPreferences(preferences));
  }

  return (
    <Screen onRefresh={calendar.refresh} testID="google-calendar">
      <TopBar onBack={() => navigation.goBack()} title="Google Calendar" />
      <OfflineNotice offline={calendar.offline} savedAt={calendar.savedAt} />
      <ErrorText>{message || calendar.error || ''}</ErrorText>

      {!data ? (
        <>
          <Skeleton height={36} width="70%" />
          <Skeleton height={120} />
        </>
      ) : null}

      {data?.google === 'unavailable' ? (
        <Banner tone="info" title="Google Calendar isn’t set up on this server">
          Everything else works without it.
        </Banner>
      ) : null}

      {data?.google === 'not_connected' ? (
        <NotConnected connecting={connecting} onConnect={connect} onLater={() => navigation.goBack()} />
      ) : null}

      {data?.google === 'connected' ? (
        <>
          <View style={styles.drop} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
            <Icon name="check" size={26} color={colors.primary} />
          </View>
          <Heading>Google Calendar is connected</Heading>
          <Txt variant="body">
            Your plan lives in DewBetter; Google gets a copy of it. Planning your week comes next.
          </Txt>
          <Facts calendar={data} />
        </>
      ) : null}

      {data?.google === 'needs_reconnect' ? (
        <>
          <Heading>Google Calendar</Heading>
          <Card tone="caution" testID="google-ended">
            <View style={styles.ended}>
              <Icon name="refresh" color={colors.caution} />
              <Txt variant="headline" style={styles.flex}>
                Not connected · Google ended access
              </Txt>
            </View>
            <Txt variant="footnote" color={colors.cautionText}>
              Changes to your plan won’t reach Google Calendar until you reconnect.
            </Txt>
            <Button title="Reconnect" size="sm" onPress={connect} loading={connecting} testID="google-reconnect" />
          </Card>
          {data.has_calendar ? (
            <>
              <Facts calendar={data} />
              <SectionTitle>Don’t want the copy any more?</SectionTitle>
              <Card>
                <Txt variant="callout">Remove the DewBetter calendar in Google Calendar.</Txt>
                <Muted>Access has already ended, so DewBetter can’t remove it for you.</Muted>
              </Card>
            </>
          ) : null}
        </>
      ) : null}

      {data && data.google !== 'unavailable' && data.google !== 'not_connected' ? (
        <>
          <SectionTitle>Your usual times</SectionTitle>
          <UsualTimes preferences={data.preferences} onSave={saveTimes} />
          <Button
            title="Disconnect Google Calendar"
            variant="danger"
            onPress={() => navigation.navigate('DisconnectGoogle')}
            testID="google-disconnect"
          />
          <Muted>Your plan stays in DewBetter.</Muted>
        </>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  points: { gap: space.sm },
  point: { flexDirection: 'row', gap: 10, alignItems: 'flex-start' },
  group: { paddingVertical: 2, gap: 0 },
  drop: {
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: colors.primarySoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  ended: { flexDirection: 'row', alignItems: 'center', gap: 10 },
});
