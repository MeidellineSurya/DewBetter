// Onboarding steps 2 and 3: the skin questions, then the avoid list. Every question says why
// it's asked and can be skipped. The profile is summarised as a "lens" at the end, so people
// see the filter their results will pass through. Saving it swaps onboarding for the tabs.

import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import Icon from '../components/Icon';
import LensCard from '../components/Lens';
import { AvoidEditor, draftFrom, type ProfileDraft, saveProfile, SkinQuestions } from '../components/ProfileFields';
import { Button, ErrorText, Heading, IconButton, LinkButton, Screen, Txt } from '../components/ui';
import { requestScanSheet } from '../lib/pendingIntent';
import { colors, fonts, space } from '../theme';

function StepDots({ step }: { step: 2 | 3 }) {
  return (
    <View style={styles.dots} accessible accessibilityLabel={`Step ${step} of 3`}>
      {[1, 2, 3].map((dot) => (
        <View key={dot} style={[styles.dot, dot === step && styles.dotOn]} />
      ))}
    </View>
  );
}

export default function ProfileSetupScreen() {
  const [step, setStep] = useState<2 | 3>(2);
  const [draft, setDraft] = useState<ProfileDraft>(draftFrom());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  async function finish(scanNext: boolean) {
    setError('');
    setSaving(true);
    try {
      if (scanNext) requestScanSheet();
      await saveProfile(draft); // App.tsx then shows the tabs
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save.');
      setSaving(false);
    }
  }

  return (
    <Screen edges={['top', 'bottom']} testID={`profile-step-${step}`}>
      <View style={styles.nav}>
        {step === 3 ? <IconButton icon="back" label="Back" onPress={() => setStep(2)} /> : <View style={styles.navSide} />}
        <StepDots step={step} />
        <View style={styles.navSide}>
          <LinkButton title="Skip" onPress={() => (step === 2 ? setStep(3) : finish(false))} testID="profile-skip" />
        </View>
      </View>

      {step === 2 ? (
        <>
          <Heading>About your skin</Heading>
          <SkinQuestions draft={draft} onChange={setDraft} />
          <Button title="Continue" onPress={() => setStep(3)} testID="profile-continue" />
        </>
      ) : (
        <>
          <Heading>Anything you avoid?</Heading>
          <Txt variant="body" color={colors.textMuted}>
            Add ingredients you’d rather not use. We’ll mark them{' '}
            <Txt variant="body" color={colors.avoid} style={styles.bold}>
              Avoid
            </Txt>{' '}
            on every label, with your reason as the source.
          </Txt>
          <AvoidEditor draft={draft} onChange={setDraft} />
          <LensCard profile={draft} title="Your lens · reading for" />
          <ErrorText>{error}</ErrorText>
          <Button
            title="Scan my first label"
            icon="scan"
            onPress={() => finish(true)}
            loading={saving}
            testID="profile-submit"
          />
          <View style={styles.later}>
            <Icon name="info" size={15} color={colors.textMuted} />
            <Txt variant="footnote" color={colors.textMuted}>
              Every answer can change later in You.
            </Txt>
          </View>
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  nav: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', minHeight: 44 },
  navSide: { minWidth: 44, alignItems: 'flex-end' },
  dots: { flexDirection: 'row', gap: 6 },
  dot: { height: 6, width: 18, borderRadius: 3, backgroundColor: colors.lineStrong },
  dotOn: { width: 28, backgroundColor: colors.primary },
  bold: { fontFamily: fonts.bold },
  later: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, marginBottom: space.md },
});
