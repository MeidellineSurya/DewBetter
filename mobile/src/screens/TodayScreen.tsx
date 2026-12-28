// The Today tab. Scan a label, one next step, this morning's or tonight's session, clashes
// worth a look, and recent scans. With an approved plan, the session comes from the plan, at
// its planned time. Without one, it lists the routines' products and how often each is used,
// without claiming *which* days: choosing days is the planner's job (DECISION_LOG.md D-047).

import { useFocusEffect } from '@react-navigation/native';
import { useCallback } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { PlanSessionOut, RoutineOut, TimeOfDay } from '../api/types';
import { clashIcon } from '../components/flags';
import Icon from '../components/Icon';
import LabelSwatch from '../components/LabelSwatch';
import { LensPills } from '../components/Lens';
import OfflineNotice from '../components/OfflineNotice';
import ReconnectCard from '../components/ReconnectCard';
import { Button, Card, ErrorText, LinkButton, Muted, Pill, Screen, SectionTitle, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { useScanActions } from '../hooks/useScanActions';
import { ageLabel, dateLine, greeting, interactionLabel, lensItems, scheduleLabel, shortDate } from '../lib/labels';
import { takeScanSheetRequest } from '../lib/pendingIntent';
import { isoDay } from '../lib/plans';
import { routinesByProduct } from '../lib/shelf';
import { timeLabel } from '../lib/times';
import type { MainTabScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';
import { colors, radius, space } from '../theme';

/** Before 3 pm, mornings; after, evenings. */
function currentSession(now: Date): 'am' | 'pm' {
  return now.getHours() < 15 ? 'am' : 'pm';
}

function inSession(time: TimeOfDay, session: 'am' | 'pm'): boolean {
  return time === session || time === 'both' || time === 'either';
}

function SessionRoutine({ routine, session }: { routine: RoutineOut; session: 'am' | 'pm' }) {
  const rules = routine.rules.filter((rule) => inSession(rule.time_of_day, session));
  if (rules.length === 0) return null;
  const word = session === 'am' ? 'Mornings' : 'Evenings';
  return (
    <View style={styles.section}>
      <View style={styles.sessionLabel}>
        <Icon name={session === 'am' ? 'sun' : 'moon'} size={15} color={session === 'am' ? colors.am : colors.pm} />
        <SectionTitle>{`${word} · ${routine.name}`}</SectionTitle>
      </View>
      <Card style={styles.sessionCard}>
        {rules.map((rule, index) => (
          <View key={rule.product_id} style={[styles.sessionRow, index < rules.length - 1 && styles.divider]}>
            <Txt variant="headline" style={styles.flex}>
              {rule.product_name}
            </Txt>
            <Pill tone={session}>{scheduleLabel(rule.time_of_day, rule.frequency)}</Pill>
          </View>
        ))}
      </Card>
    </View>
  );
}

function PlannedSession({ session, part, onOpen }: { session: PlanSessionOut | undefined; part: 'am' | 'pm'; onOpen: () => void }) {
  const word = part === 'am' ? 'This morning' : 'Tonight';
  return (
    <View style={styles.section}>
      <View style={styles.sessionLabel}>
        <Icon name={part === 'am' ? 'sun' : 'moon'} size={15} color={part === 'am' ? colors.am : colors.pm} />
        <SectionTitle>{`${word}’s plan`}</SectionTitle>
      </View>
      <Card onPress={onOpen} style={styles.sessionCard} accessibilityLabel={`${word}’s plan`} testID="today-plan">
        {session ? (
          <>
            <Muted>{`${timeLabel(session.start_time)} · from your plan`}</Muted>
            {session.products.map((use, index) => (
              <View key={`${use.product_name}-${index}`} style={styles.sessionRow}>
                <Txt variant="caption" color={colors.textMuted} style={styles.number}>
                  {index + 1}
                </Txt>
                <Txt variant="headline" style={styles.flex}>
                  {use.product_name}
                </Txt>
              </View>
            ))}
          </>
        ) : (
          <Muted>{`Nothing planned ${part === 'am' ? 'this morning' : 'this evening'}.`}</Muted>
        )}
      </Card>
    </View>
  );
}

export default function TodayScreen({ navigation }: MainTabScreenProps<'Today'>) {
  const profile = useCachedResource('profile', api.getProfile);
  const products = useCachedResource('products', api.listProducts);
  const routines = useCachedResource('routines', api.listRoutines);
  const conflicts = useCachedResource('conflicts', api.listConflicts);
  const scans = useCachedResource('scans', api.listScans);
  const plan = useCachedResource('plan:current', api.getCurrentPlan);
  const { takePhoto, choosePhoto, typeList, error } = useScanActions();

  // Onboarding's "Scan my first label" asked for the scan sheet.
  useFocusEffect(
    useCallback(() => {
      if (takeScanSheetRequest()) navigation.navigate('ScanSheet');
    }, [navigation]),
  );

  const now = new Date();
  const session = currentSession(now);
  const activeRoutines = (routines.data ?? []).filter((routine) => routine.is_active);
  const memberships = routinesByProduct(routines.data ?? []);
  const notInRoutine = (products.data ?? []).find((product) => !memberships.has(product.id));
  const someNotDaily = activeRoutines.some((routine) =>
    routine.rules.some((rule) => inSession(rule.time_of_day, session) && rule.frequency.kind !== 'daily'),
  );
  const productName = new Map((products.data ?? []).map((product) => [product.id, product.name]));
  const recent = (scans.data ?? []).slice(0, 3);
  const planToday = plan.data?.days.find((day) => day.day === isoDay(now));
  const plannedSession = planToday?.sessions.find((s) => s.part === session);
  const clashes = (conflicts.data ?? []).slice(0, 3);

  return (
    <Screen
      onRefresh={() => {
        invalidate('calendar'); // the reconnect card looks after itself
        return Promise.all([
          profile.refresh(),
          products.refresh(),
          routines.refresh(),
          conflicts.refresh(),
          scans.refresh(),
          plan.refresh(),
        ]);
      }}
      testID="today"
    >
      <View style={styles.header}>
        <View style={styles.flex}>
          <Muted>{dateLine(now)}</Muted>
          <Txt variant="display" accessibilityRole="header">
            {greeting(now)}
          </Txt>
        </View>
        {profile.data && lensItems(profile.data).length ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Your profile lens"
            onPress={() => navigation.navigate('You')}
            style={styles.lens}
          >
            <LensPills profile={{ ...profile.data, avoided_ingredients: profile.data.avoided_ingredients.slice(0, 1) }} size="sm" />
          </Pressable>
        ) : null}
      </View>
      <OfflineNotice offline={scans.offline} savedAt={scans.savedAt} />
      <ReconnectCard />

      <Card tone="primary" style={styles.scanCard}>
        <Txt variant="title" color={colors.onPrimary}>
          Read a new label
        </Txt>
        <Txt variant="footnote" color={colors.onPrimaryMuted}>
          Photograph the ingredient list, pick a photo, or type it.
        </Txt>
        <View style={styles.scanActions}>
          <Button title="Take photo" icon="camera" variant="light" size="sm" onPress={takePhoto} style={styles.flex} testID="today-take-photo" />
          <Pressable accessibilityRole="button" accessibilityLabel="Choose a photo" onPress={choosePhoto} style={styles.squareButton} testID="today-choose-photo">
            <Icon name="photo" color={colors.onPrimary} />
          </Pressable>
          <Pressable accessibilityRole="button" accessibilityLabel="Type the list" onPress={typeList} style={styles.squareButton} testID="today-type">
            <Icon name="type" color={colors.onPrimary} />
          </Pressable>
        </View>
      </Card>
      <ErrorText>{error}</ErrorText>

      {notInRoutine ? (
        <Card
          onPress={() => navigation.navigate('Product', { productId: notInRoutine.id })}
          style={styles.nextStep}
          accessibilityLabel={`Next step: ${notInRoutine.name} isn’t in a routine yet`}
        >
          <View style={styles.nextIcon}>
            <Icon name="routine" color={colors.primary} />
          </View>
          <View style={styles.flex}>
            <Txt variant="label" color={colors.primary}>
              Next step
            </Txt>
            <Txt variant="headline">{`${notInRoutine.name} isn’t in a routine yet`}</Txt>
          </View>
          <Icon name="chevron" />
        </Card>
      ) : null}

      {planToday && plan.data ? (
        <PlannedSession
          session={plannedSession}
          part={session}
          onOpen={() => navigation.navigate('PlanWeek', { planId: plan.data!.id })}
        />
      ) : (
        <>
          {activeRoutines.map((routine) => (
            <SessionRoutine key={routine.id} routine={routine} session={session} />
          ))}
          {someNotDaily ? (
            <Muted>
              {`Which ${session === 'am' ? 'mornings' : 'evenings'}? Plan your week on the Routines tab: DewBetter picks them, keeping clashing products apart.`}
            </Muted>
          ) : null}
        </>
      )}

      {clashes.length ? (
        <View style={styles.section}>
          <SectionTitle>Clashes worth a look</SectionTitle>
          {clashes.map((conflict) => (
            <Card
              key={conflict.id}
              tone="clash"
              onPress={() => navigation.navigate('Product', { productId: conflict.products[0].id })}
              style={styles.clash}
              accessibilityLabel={`${conflict.products.map((p) => p.name).join(' and ')}: ${interactionLabel(conflict.kind)}`}
            >
              <Icon name={clashIcon(conflict.kind)} />
              <View style={styles.flex}>
                <Txt variant="headline">{conflict.products.map((p) => p.name).join(' · ')}</Txt>
                <Txt variant="footnote" color={colors.textOnTint}>
                  {interactionLabel(conflict.kind)}
                </Txt>
              </View>
              <Icon name="chevron" />
            </Card>
          ))}
        </View>
      ) : null}

      <View style={styles.section}>
        <View style={styles.recentHeader}>
          <SectionTitle>Recent scans</SectionTitle>
          {recent.length ? <LinkButton title="All" onPress={() => navigation.navigate('AllScans')} /> : null}
        </View>
        {scans.data && recent.length === 0 ? (
          <Muted>No scans yet. Any skincare label works, even products no database knows.</Muted>
        ) : null}
        {recent.map((scan) => (
          <Pressable
            key={scan.id}
            accessibilityRole="button"
            onPress={() => navigation.navigate('Results', { scanId: scan.id })}
            style={({ pressed }) => [styles.scanRow, pressed && styles.pressed]}
          >
            <LabelSwatch text={scan.raw_text} height={48} fontSize={5.5} paddingTop={6} borderRadius={14} style={styles.thumb} />
            <View style={styles.flex}>
              <Txt variant="headline">
                {(scan.product_id && productName.get(scan.product_id)) || `Scan · ${shortDate(new Date(scan.created_at))}`}
              </Txt>
              <Muted>{scan.input_method === 'typed' ? 'Typed list' : 'Photo'}</Muted>
            </View>
            <Muted>{ageLabel(Date.parse(scan.created_at))}</Muted>
          </Pressable>
        ))}
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'flex-start', gap: space.xs },
  lens: {
    maxWidth: 170,
    padding: space.xs,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.primaryLine,
    backgroundColor: colors.surface,
    marginTop: 6,
  },
  scanCard: { padding: 18, gap: space.sm, borderWidth: 0 },
  scanActions: { flexDirection: 'row', gap: space.xs },
  squareButton: {
    width: 46,
    height: 46,
    borderRadius: radius.pill,
    backgroundColor: colors.onPrimaryFillSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  nextStep: { flexDirection: 'row', alignItems: 'center', gap: space.sm, borderWidth: 1.5, borderColor: colors.primary },
  nextIcon: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: colors.primarySoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  section: { gap: space.xs },
  sessionLabel: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  sessionCard: { paddingVertical: space.xxs, gap: 0 },
  sessionRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 52 },
  divider: { borderBottomWidth: 1, borderBottomColor: colors.lineFaint },
  clash: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  recentHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  scanRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 52 },
  thumb: { width: 48, paddingHorizontal: 6 },
  pressed: { opacity: 0.7 },
  number: { width: 16 },
  flex: { flex: 1 },
});
