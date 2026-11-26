// Sign in. After the API ends a session, this says so, so it doesn't look like a fresh start.

import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { useAuth } from '../auth/AuthContext';
import Icon from '../components/Icon';
import { Button, ErrorText, Heading, LinkButton, Muted, Screen, TextField, TopBar, Txt } from '../components/ui';
import type { RootStackScreenProps } from '../navigation/types';
import { colors, space } from '../theme';

export default function SignInScreen({ navigation }: RootStackScreenProps<'SignIn'>) {
  const { signIn, sessionEnded } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit() {
    setError('');
    setBusy(true);
    try {
      await signIn(email.trim(), password);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen edges={['top', 'bottom']} testID="sign-in">
      <TopBar onBack={navigation.canGoBack() ? () => navigation.goBack() : undefined} />
      {sessionEnded ? (
        <>
          <View style={styles.lock}>
            <Icon name="lock" size={26} />
          </View>
          <Heading>Your session has ended. Please sign in again.</Heading>
          <Txt variant="body" color={colors.textOnTint}>
            For your security we sign you out after a while. Your shelf and routines are safe.
          </Txt>
        </>
      ) : (
        <Heading>Welcome back</Heading>
      )}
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
        textContentType="password"
        placeholder="At least 12 characters"
      />
      <ErrorText>{error}</ErrorText>
      <Button title="Sign in" testID="auth-submit" onPress={submit} loading={busy} disabled={!email.trim() || !password} />
      <View style={styles.create}>
        <Muted>New here?</Muted>
        <LinkButton title="Create an account" onPress={() => navigation.replace('CreateAccount')} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  lock: {
    width: 56,
    height: 56,
    borderRadius: 18,
    backgroundColor: colors.sand,
    alignItems: 'center',
    justifyContent: 'center',
  },
  create: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: space.xxs },
});
