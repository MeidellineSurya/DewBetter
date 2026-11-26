// The three ways into a scan, shared by the scan sheet, Today and the Reading screen's
// "Retake": take a photo with the phone's camera, choose one from the library, or type the
// list. A photo goes on to the Reading screen; typing opens its own screen.

import { useNavigation } from '@react-navigation/native';
import type { NativeStackNavigationProp } from '@react-navigation/native-stack';
import * as ImagePicker from 'expo-image-picker';
import { useState } from 'react';

import type { RootStackParamList } from '../navigation/types';

// JPEG at 80% quality keeps a phone photo well under the API's 10 MB limit, with plenty of
// detail for OCR (the API shrinks anything over 4,000 pixels anyway).
const PHOTO_OPTIONS: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], quality: 0.8 };

/**
 * `replace`: the caller is a sheet or the Reading screen, which the next screen should replace
 * rather than sit on top of.
 */
export function useScanActions({ replace = false }: { replace?: boolean } = {}) {
  const navigation = useNavigation<NativeStackNavigationProp<RootStackParamList>>();
  const [error, setError] = useState('');

  function openReading(uri: string) {
    if (replace) navigation.replace('Reading', { uri });
    else navigation.navigate('Reading', { uri });
  }

  function openTypeList() {
    if (replace) navigation.replace('TypeList');
    else navigation.navigate('TypeList');
  }

  async function takePhoto() {
    setError('');
    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (!permission.granted) {
      setError(
        permission.canAskAgain
          ? 'DewBetter needs the camera to photograph labels.'
          : 'Camera access is off. Turn it on in Settings to photograph labels.',
      );
      return;
    }
    const result = await ImagePicker.launchCameraAsync(PHOTO_OPTIONS);
    if (!result.canceled) openReading(result.assets[0].uri);
  }

  async function choosePhoto() {
    setError('');
    // The system photo picker needs no permission prompt (expo-image-picker docs).
    const result = await ImagePicker.launchImageLibraryAsync(PHOTO_OPTIONS);
    if (!result.canceled) openReading(result.assets[0].uri);
  }

  function typeList() {
    setError('');
    openTypeList();
  }

  return { takePhoto, choosePhoto, typeList, error };
}
