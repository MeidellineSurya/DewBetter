// Name a new routine. Opened from a product's "Add to a routine", it goes straight on to
// choosing when to use that product in it.

import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import { Button, ErrorText, Heading, IconButton, Muted, Screen, TextField } from '../components/ui';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';
import { space } from '../theme';

export default function NewRoutineScreen({ route, navigation }: RootStackScreenProps<'NewRoutine'>) {
  const { productId } = route.params;
  const [name, setName] = useState('');
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState('');

  async function create() {
    setError('');
    setCreating(true);
    try {
      const routine = await api.createRoutine({ name: name.trim() });
      invalidate('routines');
      if (productId) navigation.replace('ScheduleRule', { routineId: routine.id, productId });
      else navigation.replace('Routine', { routineId: routine.id });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not create the routine.');
    } finally {
      setCreating(false);
    }
  }

  return (
    <Screen edges={['top', 'bottom']}>
      <View style={styles.header}>
        <Heading size="title">New routine</Heading>
        <IconButton icon="close" label="Close" onPress={() => navigation.goBack()} />
      </View>
      <Muted>A routine is a set of products and when you use each one, like “Evening” or “Winter”.</Muted>
      <TextField
        label="Name"
        testID="routine-name"
        value={name}
        onChangeText={setName}
        placeholder="e.g. Wind down"
        autoFocus
        onSubmitEditing={() => name.trim() && create()}
      />
      <ErrorText>{error}</ErrorText>
      <Button title="Create routine" testID="routine-create" onPress={create} loading={creating} disabled={!name.trim()} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginTop: space.xs },
});
