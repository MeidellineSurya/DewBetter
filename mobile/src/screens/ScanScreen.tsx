// The Scan tab: photograph a label, pick a photo, or type the list. Then show the results.

import * as ImagePicker from 'expo-image-picker';
import { useState } from 'react';
import { ActivityIndicator, Linking, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { ScanWithAnalysisOut } from '../api/types';
import OfflineNotice from '../components/OfflineNotice';
import {
  Button,
  Card,
  ErrorText,
  Heading,
  ListRow,
  Muted,
  Screen,
  SectionTitle,
  TextField,
} from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { ageLabel } from '../lib/labels';
import type { MainTabScreenProps } from '../navigation/types';
import { invalidate, writeCache } from '../storage/cache';
import { space } from '../theme';

// JPEG at 80% quality keeps a phone photo well under the API's 10 MB limit, with plenty of
// detail for OCR (the API shrinks anything over 4,000 pixels anyway).
const PHOTO_OPTIONS: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], quality: 0.8 };

export default function ScanScreen({ navigation }: MainTabScreenProps<'Scan'>) {
  const scans = useCachedResource('scans', api.listScans);
  const [busy, setBusy] = useState<'photo' | 'text' | null>(null);
  const [error, setError] = useState('');
  const [typing, setTyping] = useState(false);
  const [text, setText] = useState('');

  async function finish(scan: ScanWithAnalysisOut) {
    await writeCache(`scan:${scan.id}`, scan); // so Results opens instantly, and offline later
    invalidate('scans');
    navigation.navigate('Results', { scanId: scan.id });
  }

  async function run(kind: 'photo' | 'text', work: () => Promise<ScanWithAnalysisOut | null>) {
    setError('');
    setBusy(kind);
    try {
      const scan = await work();
      if (scan) await finish(scan);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Something went wrong.');
    } finally {
      setBusy(null);
    }
  }

  async function takePhoto() {
    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (!permission.granted) {
      setError(
        permission.canAskAgain
          ? 'DewBetter needs the camera to photograph labels.'
          : 'Camera access is off. Turn it on in Settings to photograph labels.',
      );
      return;
    }
    run('photo', async () => {
      const result = await ImagePicker.launchCameraAsync(PHOTO_OPTIONS);
      if (result.canceled) return null;
      return api.scanPhoto(result.assets[0].uri);
    });
  }

  function choosePhoto() {
    // The system photo picker needs no permission prompt (expo-image-picker docs).
    run('photo', async () => {
      const result = await ImagePicker.launchImageLibraryAsync(PHOTO_OPTIONS);
      if (result.canceled) return null;
      return api.scanPhoto(result.assets[0].uri);
    });
  }

  function analyseText() {
    run('text', async () => {
      const scan = await api.scanText(text.trim());
      setText('');
      setTyping(false);
      return scan;
    });
  }

  return (
    <Screen safeTop onRefresh={scans.refresh}>
      <Heading>Scan a label</Heading>
      <Muted>Photograph the ingredient list, fill the frame with it, and keep it in focus.</Muted>

      <Card>
        {busy === 'photo' ? (
          <View style={styles.progress}>
            <ActivityIndicator />
            <Muted>Reading the label… this usually takes a few seconds.</Muted>
          </View>
        ) : (
          <>
            <Button title="Take a photo" onPress={takePhoto} disabled={busy !== null} />
            <Button title="Choose a photo" variant="secondary" onPress={choosePhoto} disabled={busy !== null} />
            <Button
              title={typing ? 'Hide typing' : 'Type the ingredients instead'}
              variant="secondary"
              onPress={() => setTyping(!typing)}
              disabled={busy !== null}
            />
          </>
        )}
        {typing ? (
          <>
            <TextField
              label="Ingredients"
              testID="scan-text"
              value={text}
              onChangeText={setText}
              multiline
              placeholder="Aqua, Glycerin, Niacinamide…"
            />
            <Button title="Analyse" testID="scan-analyse" onPress={analyseText} loading={busy === 'text'} disabled={!text.trim()} />
          </>
        ) : null}
        <ErrorText>{error}</ErrorText>
        {error.startsWith('Camera access is off') ? (
          <Button title="Open Settings" variant="secondary" onPress={() => Linking.openSettings()} />
        ) : null}
      </Card>

      <SectionTitle>Recent scans</SectionTitle>
      <OfflineNotice offline={scans.offline} savedAt={scans.savedAt} />
      {scans.data?.length === 0 ? <Muted>Nothing yet. Your scans will appear here.</Muted> : null}
      {scans.data?.map((scan) => (
        <ListRow
          key={scan.id}
          title={(scan.cleaned_ingredients ?? []).slice(0, 3).join(', ') || 'No ingredients found'}
          subtitle={`${scan.input_method === 'typed' ? 'Typed' : 'Photo'} · ${ageLabel(Date.parse(scan.created_at))}`}
          onPress={() => navigation.navigate('Results', { scanId: scan.id })}
        />
      ))}
    </Screen>
  );
}

const styles = StyleSheet.create({
  progress: { alignItems: 'center', gap: space.sm, paddingVertical: space.lg },
});
