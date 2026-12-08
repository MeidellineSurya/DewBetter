// Plan my week (DECISION_LOG.md D-054). One screen through the plan's life:
//   drafting   the dew loader, with what the planner is doing
//   review     the proposed week, day by day: sessions, busy times, open questions
//   approved   "Your week is planned", and the copy in Google Calendar
//   failed     why, and a way to try again
// Nothing reaches Google until the person has seen the whole week, answered every question
// and approved it. The assistant's voice is marked with the sparkle, as on the design board.

import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { ApiError } from '../api/client';
import * as api from '../api/endpoints';
import type { PlanDayOut, PlanOut, PlanSessionOut } from '../api/types';
import DewLoader from '../components/DewLoader';
import Icon from '../components/Icon';
import OfflineNotice from '../components/OfflineNotice';
import { Banner, Button, Card, ErrorText, Heading, LinkButton, ListRow, Muted, Pill, Screen, SectionTitle, Skeleton, TextField, TopBar, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { shortDate } from '../lib/labels';
import { count, dayAfter, dayParts, nextQuestion, planRange } from '../lib/plans';
import { phoneTimeZone, timeLabel } from '../lib/times';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate, readCache, writeCache } from '../storage/cache';
import { colors, fonts, radius, space } from '../theme';

const POLL_MS = 1500;

export default function PlanWeekScreen({ navigation, route }: RootStackScreenProps<'PlanWeek'>) {
  const { planId, firstDay } = route.params;
  if (!planId) {
    return <StartPlan firstDay={firstDay} onStarted={(id) => navigation.setParams({ planId: id, firstDay: undefined })} onBack={() => navigation.goBack()} />;
  }
  return <PlanView planId={planId} navigation={navigation} />;
}

/** Anything to plan around, in the person's own words (D-062), then start drafting and hand
 * over to the plan itself. Last week's wishes aren't filled in, since "away Thursday" rarely
 * holds twice; a link offers them instead. */
function StartPlan({ firstDay, onStarted, onBack }: { firstDay?: string; onStarted: (id: string) => void; onBack: () => void }) {
  const [wishes, setWishes] = useState('');
  const [lastWishes, setLastWishes] = useState('');
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    readCache<PlanOut>('plan:current').then((cached) => setLastWishes(cached?.value.wishes ?? ''));
  }, []);

  async function start() {
    setError('');
    setStarting(true);
    try {
      const plan = await api.startPlan(phoneTimeZone(), firstDay, wishes);
      await writeCache(`plan:${plan.id}`, plan);
      onStarted(plan.id);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not start planning.');
      setStarting(false);
    }
  }

  return (
    // The button sits under the field, not in a footer, so the keyboard never hides it.
    <Screen testID="plan-start">
      <TopBar onBack={onBack} title="Plan my week" />
      <Heading size="title">{firstDay ? `7 days from ${shortDate(new Date(`${firstDay}T12:00:00`))}` : 'The next 7 days'}</Heading>
      <TextField
        label="Anything to plan around?"
        hint="(optional)"
        value={wishes}
        onChangeText={setWishes}
        multiline
        maxLength={WISHES_MAX}
        placeholder="e.g. I’m away Thursday to Saturday. Keep weekends light. Vitamin C in the mornings."
        help="In your own words. You’ll see what was understood before you approve anything."
        testID="plan-wishes"
      />
      {lastWishes && lastWishes !== wishes ? (
        <LinkButton title="Use what you wrote last time" onPress={() => setWishes(lastWishes)} testID="plan-wishes-last" />
      ) : null}
      <ErrorText>{error}</ErrorText>
      <Button title="Plan my week" icon="spark" onPress={start} loading={starting} testID="plan-start-button" />
    </Screen>
  );
}

/** Mirrors the API's limit (schemas/common.py Wishes). */
const WISHES_MAX = 500;

function PlanView({ planId, navigation }: { planId: string; navigation: RootStackScreenProps<'PlanWeek'>['navigation'] }) {
  const plan = useCachedResource(`plan:${planId}`, () => api.getPlan(planId));
  const calendar = useCachedResource('calendar', api.getCalendar);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const data = plan.data;
  const { refresh } = plan;

  // The planner and the copy to Google run on the server: check back until they're done.
  const waiting = data?.status === 'drafting' || data?.copy_status === 'copying';
  useEffect(() => {
    if (!waiting) return undefined;
    const timer = setInterval(() => refresh(), POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, refresh]);

  async function act(call: () => Promise<PlanOut>) {
    setError('');
    setWorking(true);
    try {
      await writeCache(`plan:${planId}`, await call());
      invalidate('plan:current', 'calendar');
    } catch (caught) {
      setError(caught instanceof ApiError || caught instanceof Error ? caught.message : 'Something went wrong.');
    } finally {
      setWorking(false);
    }
  }

  const open = data ? nextQuestion(data) : undefined;
  const google = calendar.data?.google === 'connected';
  let footer = null;
  if (data?.status === 'review') {
    footer = open ? (
      <Button
        title={`Answer ${count(data.summary.open_questions, 'question', 'questions')} to continue`}
        onPress={() => navigation.navigate('PlanQuestion', { planId, questionId: open.id })}
        testID="plan-answer"
      />
    ) : (
      <Button
        title={google ? 'Approve and copy to Google' : 'Approve plan'}
        icon="check"
        onPress={() => act(() => api.approvePlan(planId))}
        loading={working}
        testID="plan-approve"
      />
    );
  }

  return (
    <Screen onRefresh={plan.refresh} footer={footer} testID="plan-week">
      <TopBar onBack={() => navigation.goBack()} title={data ? planRange(data.first_day, data.last_day) : 'Plan my week'} />
      <OfflineNotice offline={plan.offline} savedAt={plan.savedAt} />
      <ErrorText>{error || plan.error || ''}</ErrorText>
      {!data ? <Skeleton height={240} /> : null}
      {data?.status === 'drafting' ? <Drafting doing={data.progress.doing} steps={data.progress.steps} /> : null}
      {data?.status === 'review' ? <Review plan={data} onQuestion={(id) => navigation.navigate('PlanQuestion', { planId, questionId: id })} /> : null}
      {data?.status === 'approved' ? (
        <Approved
          plan={data}
          google={google}
          working={working}
          onCopy={() => act(() => api.copyPlan(planId))}
          onNext={() => navigation.replace('PlanWeek', { firstDay: dayAfter(data.last_day) })}
          onAgain={() => navigation.replace('PlanWeek', {})}
        />
      ) : null}
      {data?.status === 'failed' || data?.status === 'discarded' ? (
        <>
          <Banner tone="error" title={data.status === 'failed' ? 'No plan this time' : 'A newer plan replaced this one'}>
            {data.note ?? ''}
          </Banner>
          <Button title="Plan again" onPress={() => navigation.replace('PlanWeek', {})} />
        </>
      ) : null}
      {data && data.status !== 'drafting' ? (
        <LinkButton title="How this was planned" onPress={() => navigation.navigate('PlanTrace', { planId })} testID="plan-trace" />
      ) : null}
    </Screen>
  );
}

function Drafting({ doing, steps }: { doing: string | null; steps: number }) {
  return (
    <View style={styles.drafting} accessibilityLiveRegion="polite" testID="plan-drafting">
      <DewLoader size={150} />
      <Txt variant="title" center>
        Planning your week
      </Txt>
      <Muted>{doing ? `${doing}…` : 'Getting ready…'}</Muted>
      {steps ? <Muted>{count(steps, 'step', 'steps')} so far</Muted> : null}
    </View>
  );
}

function Voice({ plan }: { plan: PlanOut }) {
  if (plan.planned_by === 'assistant') {
    return (
      <View style={styles.voice}>
        <Icon name="spark" color={colors.primary} />
        <Heading size="title">Your week, proposed</Heading>
      </View>
    );
  }
  return (
    <>
      <Heading size="title">Your week, proposed</Heading>
      <Banner tone="info" title="Planned without the assistant">
        {plan.note ?? 'The planning model is turned off, so plain rules planned it.'}
      </Banner>
    </>
  );
}

function Review({ plan, onQuestion }: { plan: PlanOut; onQuestion: (id: string) => void }) {
  const anyBusy = plan.days.some((day) => day.busy.length);
  return (
    <>
      <Voice plan={plan} />
      <View style={styles.pills}>
        <Pill tone="ok" icon="check">
          {`${count(plan.summary.sessions, 'session', 'sessions')} fit`}
        </Pill>
        {plan.summary.open_questions ? (
          <Pill tone="caution" icon="guess">
            {count(plan.summary.open_questions, 'question', 'questions')}
          </Pill>
        ) : null}
        {plan.summary.kept_apart.map((pair) => (
          <Pill key={pair} tone="clash" icon="clash">
            {`${pair} kept apart`}
          </Pill>
        ))}
      </View>
      <WishesRead plan={plan} />
      {!plan.calendar_checked ? (
        <Banner tone="warn" title="Busy times weren’t checked">
          Google Calendar couldn’t be read, so this week ignores your calendar.
        </Banner>
      ) : null}
      <Days plan={plan} onQuestion={onQuestion} />
      {anyBusy ? <Muted>Grey stripes are your busy times. We can’t see what they are.</Muted> : null}
    </>
  );
}

/** The wishes as the planner read them: what it understood, what the routines' rules didn't
 * allow this week, and what it couldn't use. The person checks these before approving. */
function WishesRead({ plan }: { plan: PlanOut }) {
  const read = plan.wishes_read;
  if (!plan.wishes || !read) return null;
  const groups: { title: string; icon: 'check' | 'caution' | 'unknown'; color: string; lines: string[] }[] = [
    { title: 'Planned around', icon: 'check', color: colors.primary, lines: read.understood },
    { title: 'Couldn’t keep this week', icon: 'caution', color: colors.caution, lines: read.not_kept },
    { title: 'Couldn’t use', icon: 'unknown', color: colors.textMuted, lines: read.unread },
  ];
  return (
    <Card testID="plan-wishes-read">
      {groups
        .filter((group) => group.lines.length)
        .map((group) => (
          <View key={group.title} style={styles.wishGroup}>
            <SectionTitle>{group.title}</SectionTitle>
            {group.lines.map((line) => (
              <View key={line} style={styles.wish}>
                <Icon name={group.icon} size={14} color={group.color} />
                <Txt variant="footnote" style={styles.flex}>
                  {line}
                </Txt>
              </View>
            ))}
          </View>
        ))}
    </Card>
  );
}

function Days({ plan, onQuestion }: { plan: PlanOut; onQuestion?: (id: string) => void }) {
  return (
    <View style={styles.days}>
      {plan.days.map((day) => (
        <DayRow key={day.day} day={day} plan={plan} onQuestion={onQuestion} />
      ))}
    </View>
  );
}

function DayRow({ day, plan, onQuestion }: { day: PlanDayOut; plan: PlanOut; onQuestion?: (id: string) => void }) {
  const { weekday, date } = dayParts(day.day);
  const open = plan.questions.filter((q) => q.answer === null && q.day === day.day);
  return (
    <View style={styles.day} testID={`plan-day-${day.day}`}>
      <View style={styles.dayName} accessible accessibilityLabel={`${weekday} ${date}`}>
        <Txt variant="caption" color={colors.textMuted}>
          {weekday}
        </Txt>
        <Txt style={styles.dayNumber}>{date}</Txt>
      </View>
      <View style={styles.dayBody}>
        {day.busy.map((range) => (
          <View key={range} style={styles.busy}>
            <Txt variant="caption" color={colors.textMuted}>{`Busy ${range}`}</Txt>
          </View>
        ))}
        {day.sessions.map((session) => {
          // A busy session is itself the question ("Wind down?"); a product that doesn't fit is
          // asked about beside the session, which stays as planned.
          const busy = open.find((q) => q.kind === 'busy' && q.part === session.part);
          return <SessionLine key={session.part} session={session} onQuestion={busy && onQuestion ? () => onQuestion(busy.id) : undefined} />;
        })}
        {open
          .filter((question) => question.kind === 'short')
          .map((question) =>
            onQuestion ? (
              <Pressable
                key={question.id}
                accessibilityRole="button"
                onPress={() => onQuestion(question.id)}
                style={styles.question}
                testID={`plan-question-${question.position}`}
              >
                <Icon name="guess" size={14} color={colors.caution} />
                <Txt variant="caption" color={colors.cautionText} style={styles.flex}>
                  {question.title}
                </Txt>
              </Pressable>
            ) : null,
          )}
        {!day.sessions.length && !day.busy.length && !day.open_questions.length ? <Muted>Nothing planned</Muted> : null}
      </View>
    </View>
  );
}

function SessionLine({ session, onQuestion }: { session: PlanSessionOut; onQuestion?: () => void }) {
  const routines = [...new Set(session.products.map((use) => use.routine_name))].join(' · ');
  const products = session.products.map((use) => use.product_name).join(', ');
  const moved = session.time_set_by === 'planner' ? ' · moved' : session.time_set_by === 'person' ? ' · your time' : '';
  const line = (
    <>
      <Icon name={session.part === 'am' ? 'sun' : 'moon'} size={14} color={session.part === 'am' ? colors.am : colors.pm} />
      <Txt variant="caption" style={styles.time}>
        {timeLabel(session.start_time)}
      </Txt>
      <Txt variant="footnote" style={styles.flex}>
        {onQuestion ? `${routines}?` : `${products}${moved}`}
      </Txt>
    </>
  );
  if (onQuestion) {
    return (
      <Pressable accessibilityRole="button" accessibilityLabel={`Question about ${routines}`} onPress={onQuestion} style={styles.question}>
        <Icon name="guess" size={14} color={colors.caution} />
        {line}
      </Pressable>
    );
  }
  return (
    <View style={styles.session} accessible accessibilityLabel={`${session.part === 'am' ? 'Morning' : 'Evening'} ${timeLabel(session.start_time)}: ${products}${moved}`}>
      {line}
    </View>
  );
}

function Approved({
  plan,
  google,
  working,
  onCopy,
  onNext,
  onAgain,
}: {
  plan: PlanOut;
  google: boolean;
  working: boolean;
  onCopy: () => void;
  onNext: () => void;
  onAgain: () => void;
}) {
  const sessions = count(plan.summary.sessions, 'session', 'sessions');
  let copy = 'Connect Google Calendar on the You tab to get a copy there.';
  if (plan.copy_status === 'copied') copy = `and ${sessions} are copied to the DewBetter calendar in Google.`;
  if (plan.copy_status === 'copying') copy = `and ${sessions} are being copied to Google Calendar…`;
  return (
    <>
      <View style={styles.drop} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
        <Icon name="check" size={26} color={colors.primary} />
      </View>
      <Heading>Your week is planned</Heading>
      <Txt variant="body" testID="plan-approved">
        {plan.copy_status === 'copied' || plan.copy_status === 'copying'
          ? `Your plan is saved in DewBetter, ${copy}`
          : `Your plan is saved in DewBetter. ${plan.copy_status === 'failed' ? '' : copy}`}
      </Txt>
      {plan.copy_status === 'failed' ? (
        <Banner tone="error" title="Some sessions didn’t reach Google Calendar">
          Your plan is safe here. Copy again, or reconnect Google Calendar if it asks you to.
        </Banner>
      ) : null}
      {plan.copy_status === 'failed' || (plan.copy_status === 'not_copied' && google) ? (
        <Button title="Copy to Google Calendar" variant="secondary" icon="calendar" onPress={onCopy} loading={working} />
      ) : null}
      <Card style={styles.group}>
        <ListRow grouped title="Calendar" trailing={<Muted>{plan.copy_status === 'copied' ? 'DewBetter' : 'In DewBetter only'}</Muted>} />
        <ListRow grouped title="Last planned" trailing={<Muted>{plan.approved_at ? shortDate(new Date(plan.approved_at)) : ''}</Muted>} />
      </Card>
      <Days plan={plan} />
      <Muted>When you change a routine, plan again: you’ll see the new week before anything changes.</Muted>
      <Button title="Plan the next 7 days" icon="calendar" onPress={onNext} testID="plan-next" />
      <Button title="Plan again from today" variant="secondary" onPress={onAgain} />
    </>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  drafting: { alignItems: 'center', gap: space.xs, paddingTop: space.lg },
  voice: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  pills: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  days: { gap: space.xs },
  wishGroup: { gap: 4 },
  wish: { flexDirection: 'row', alignItems: 'flex-start', gap: 6 },
  day: {
    flexDirection: 'row',
    gap: 10,
    alignItems: 'center',
    paddingVertical: space.xs,
    paddingHorizontal: 10,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.line,
  },
  dayName: { width: 44, alignItems: 'center' },
  dayNumber: { fontFamily: fonts.display, fontSize: 20, lineHeight: 24, color: colors.text },
  dayBody: { flex: 1, gap: 4 },
  session: { flexDirection: 'row', alignItems: 'center', gap: 5 },
  time: { fontFamily: fonts.mono, color: colors.text },
  busy: {
    alignSelf: 'flex-start',
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: radius.pill,
    backgroundColor: colors.sand,
    borderWidth: 1,
    borderColor: colors.line,
    borderStyle: 'dashed',
  },
  question: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: radius.md,
    backgroundColor: colors.cautionSoft,
    borderWidth: 1.5,
    borderColor: colors.caution,
    borderStyle: 'dashed',
  },
  group: { paddingVertical: 2, gap: 0 },
  drop: {
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: colors.primarySoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
