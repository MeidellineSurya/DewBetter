// Type or paste an ingredient list. Typed lists skip the label-reading model (D-037), so the
// answer is quick and there's no reading screen: the results open straight away.

import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { NetworkError } from '../api/client';
import * as api from '../api/endpoints';
import { Banner, Button, Heading, Muted, Screen, TextField, TopBar } from '../components/ui';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate, writeCache } from '../storage/cache';
import { space } from '../theme';

const EXAMPLE = 'Separate them with commas, like: Aqua, Glycerin, Niacinamide.';

export default function TypeListScreen({ navigation }: RootStackScreenProps<'TypeList'>) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(''); // about the text itself: the field is outlined
  const [offline, setOffline] = useState(false); // not the text's fault: a calm banner instead

  async function analyse() {
    setError('');
    setOffline(false);
    setBusy(true);
    try {
      const scan = await api.scanText(text.trim());
      await writeCache(`scan:${scan.id}`, scan); // so Results opens instantly, and offline later
      invalidate('scans');
      if (!scan.analysis.ingredients.some((entry) => entry.match)) {
        setError('We couldn’t find ingredients in this text.');
        return;
      }
      navigation.replace('Results', { scanId: scan.id, fresh: true });
    } catch (caught) {
      if (caught instanceof NetworkError) setOffline(true);
      else setError(caught instanceof Error ? caught.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen edges={['top', 'bottom']}>
      <TopBar icon="close" onBack={() => navigation.goBack()} />
      <Heading>Type the list</Heading>
      <Muted>Copied from a website or the box? Paste the whole list. One per line works too.</Muted>
      <TextField
        label="Ingredients"
        testID="scan-text"
        value={text}
        onChangeText={(value) => {
          setText(value);
          if (error) setError('');
        }}
        multiline
        autoFocus
        placeholder="Aqua, Glycerin, Niacinamide…"
        error={error || undefined}
        help={EXAMPLE}
      />
      {offline ? (
        <Banner tone="info" icon="wifiOff" title="You’re offline">
          Reading a list needs a connection. Your shelf and past scans still open offline.
        </Banner>
      ) : null}
      <View style={styles.actions}>
        <Button title="Analyse" testID="scan-analyse" onPress={analyse} loading={busy} disabled={!text.trim()} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  actions: { marginTop: space.xs },
});

