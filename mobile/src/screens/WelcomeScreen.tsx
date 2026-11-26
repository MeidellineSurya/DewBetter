// Sign in, or create an account. The first screen of onboarding.

import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { ApiError } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { Button, Card, Chip, ChipRow, ErrorText, Muted, Screen, TextField } from '../components/ui';
import { colors, space, type } from '../theme';

const MIN_PASSWORD_LENGTH = 12; // the API's rule (DECISION_LOG.md D-018)

export default function WelcomeScreen() {
  const { signIn, register } = useAuth();
  const [mode, setMode] = useState<'signIn' | 'register'>('register');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const passwordTooShort = mode === 'register' && password.length < MIN_PASSWORD_LENGTH;

  async function submit() {
    setError('');
    setBusy(true);
    try {
      if (mode === 'register') await register(email.trim(), password);
      else await signIn(email.trim(), password);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Something went wrong.');
      if (caught instanceof ApiError && caught.status === 409) setMode('signIn');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen safeTop>
      <View style={styles.hero}>
        <Text style={styles.brand}>DewBetter</Text>
        <Text style={styles.tagline}>
          Scan a skincare label. See what matters for your skin, and plan your routine around it.
        </Text>
      </View>

      <Card>
        <ChipRow>
          <Chip label="Create account" selected={mode === 'register'} onPress={() => setMode('register')} />
          <Chip label="Sign in" selected={mode === 'signIn'} onPress={() => setMode('signIn')} />
        </ChipRow>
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
          textContentType={mode === 'register' ? 'newPassword' : 'password'}
          help={mode === 'register' ? `At least ${MIN_PASSWORD_LENGTH} characters.` : undefined}
        />
        <ErrorText>{error}</ErrorText>
        <Button
          title={mode === 'register' ? 'Create account' : 'Sign in'}
          onPress={submit}
          testID="auth-submit"
          loading={busy}
          disabled={!email.trim() || !password || passwordTooShort}
        />
      </Card>

      <Muted>
        DewBetter explains ingredients using cited sources. It isn’t medical advice: ask a
        dermatologist about anything that worries you.
      </Muted>
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { gap: space.sm, paddingVertical: space.xl },
  brand: { fontSize: 34, fontWeight: '800', color: colors.primary, letterSpacing: -0.5 },
  tagline: { fontSize: type.title, color: colors.text, lineHeight: 24 },
});
