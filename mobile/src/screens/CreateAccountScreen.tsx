// Onboarding step 1: the account. The 12-character rule is a live counter instead of an error
// after submitting, and suggesting a phrase makes the long minimum feel easy.

import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { ApiError } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import Icon from '../components/Icon';
import { Button, ErrorText, Heading, LinkButton, Muted, Screen, TextField, TopBar, Txt } from '../components/ui';
import type { RootStackScreenProps } from '../navigation/types';
import { colors, fonts, space } from '../theme';

const MIN_PASSWORD_LENGTH = 12; // the API's rule (DECISION_LOG.md D-018)

/** Three bars that fill as the password approaches, then reaches, the minimum. */
function LengthBars({ length }: { length: number }) {
  const filled = Math.min(3, Math.floor((length / MIN_PASSWORD_LENGTH) * 3));
  return (
    <View style={styles.bars} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {[0, 1, 2].map((bar) => (
        <View key={bar} style={[styles.bar, bar < filled && styles.barFilled]} />
      ))}
    </View>
  );
}

export default function CreateAccountScreen({ navigation }: RootStackScreenProps<'CreateAccount'>) {
  const { register } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const longEnough = password.length >= MIN_PASSWORD_LENGTH;

  async function submit() {
    setError('');
    setBusy(true);
    try {
      await register(email.trim(), password);
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.status === 409
          ? 'There’s already an account with this email. Sign in instead.'
          : caught instanceof Error
            ? caught.message
            : 'Something went wrong.',
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen edges={['top', 'bottom']} testID="create-account">
      <TopBar onBack={() => navigation.goBack()} title="Step 1 of 3" />
      <Heading>Create your account</Heading>
      <Txt variant="body" color={colors.textMuted}>
        So your shelf, routines and profile follow you to any phone.
      </Txt>
      <TextField
        label="Email"
        testID="email"
        value={email}
        onChangeText={setEmail}
        autoCapitalize="none"
        autoComplete="email"
        keyboardType="email-address"
        textContentType="emailAddress"
      />
      <TextField
        label="Password"
        testID="password"
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        textContentType="newPassword"
        help={
          <View style={styles.passwordHelp}>
            <LengthBars length={password.length} />
            {longEnough ? (
              <View style={styles.good}>
                <Icon name="check" size={16} color={colors.primary} />
                <Txt variant="footnote" color={colors.primary} style={styles.goodText}>
                  {`${password.length} characters. You’re good.`}
                </Txt>
              </View>
            ) : (
              <Txt variant="footnote" color={colors.textMuted} accessibilityLiveRegion="polite">
                {`${password.length} of ${MIN_PASSWORD_LENGTH} characters`}
              </Txt>
            )}
            <Muted>At least 12 characters. A short phrase is easier to remember than a code.</Muted>
          </View>
        }
      />
      <ErrorText>{error}</ErrorText>
      <Button title="Continue" testID="auth-submit" onPress={submit} loading={busy} disabled={!email.trim() || !longEnough} />
      <View style={styles.signIn}>
        <Muted>Already have an account?</Muted>
        <LinkButton title="Sign in" onPress={() => navigation.replace('SignIn')} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  passwordHelp: { gap: 6 },
  bars: { flexDirection: 'row', gap: 4 },
  bar: { flex: 1, height: 5, borderRadius: 3, backgroundColor: colors.lineStrong },
  barFilled: { backgroundColor: colors.primary },
  good: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  goodText: { fontFamily: fonts.semibold },
  signIn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: space.xxs },
});
