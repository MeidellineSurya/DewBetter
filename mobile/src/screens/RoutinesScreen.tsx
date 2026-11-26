// The Routines tab: named sets of products, each with when to use them.

import { useState } from 'react';

import * as api from '../api/endpoints';
import OfflineNotice from '../components/OfflineNotice';
import { Button, Card, ErrorText, Heading, ListRow, Muted, Pill, Screen, TextField } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import type { MainTabScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';

export default function RoutinesScreen({ navigation }: MainTabScreenProps<'Routines'>) {
  const routines = useCachedResource('routines', api.listRoutines);
  const [name, setName] = useState('');
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState('');

  async function create() {
    setError('');
    setCreating(true);
    try {
      const routine = await api.createRoutine({ name: name.trim() });
      setName('');
      invalidate('routines');
      navigation.navigate('Routine', { routineId: routine.id });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not create the routine.');
    } finally {
      setCreating(false);
    }
  }

  return (
    <Screen safeTop onRefresh={routines.refresh}>
      <Heading>Routines</Heading>
      <Muted>
        A routine is a set of products and when you use each one, like “Evening” or “Winter”.
        Active routines are the ones DewBetter will plan into your calendar.
      </Muted>
      <OfflineNotice offline={routines.offline} savedAt={routines.savedAt} />
      {routines.data?.map((routine) => (
        <ListRow
          key={routine.id}
          title={routine.name}
          subtitle={
            routine.rules.length
              ? routine.rules.map((rule) => rule.product_name).join(', ')
              : 'No products yet'
          }
          right={routine.is_active ? null : <Pill tone="info">Paused</Pill>}
          onPress={() => navigation.navigate('Routine', { routineId: routine.id })}
        />
      ))}
      <Card>
        <TextField label="New routine" testID="routine-name" value={name} onChangeText={setName} placeholder="e.g. Evening" />
        <ErrorText>{error}</ErrorText>
        <Button title="Create routine" testID="routine-create" onPress={create} loading={creating} disabled={!name.trim()} />
      </Card>
    </Screen>
  );
}
