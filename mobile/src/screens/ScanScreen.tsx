import { useEffect, useState } from 'react';
import { Button, Text } from 'react-native';

import { API_BASE_URL, type BackendStatus, checkBackendHealth } from '../api/client';
import StubScreen from '../components/StubScreen';
import type { MainTabScreenProps } from '../navigation/types';

export default function ScanScreen({ navigation }: MainTabScreenProps<'Scan'>) {
  const [backend, setBackend] = useState<BackendStatus | 'checking'>('checking');

  useEffect(() => {
    // Ignore the result if the screen unmounted before the request finished.
    let active = true;
    checkBackendHealth().then((status) => {
      if (active) setBackend(status);
    });
    return () => {
      active = false;
    };
  }, []);

  return (
    <StubScreen
      title="Scan a label"
      builtIn="Phase 8"
      description="Camera capture of an ingredient label goes here. The photo is sent to POST /scan, which arrives in Phase 4."
    >
      <Text>
        Backend at {API_BASE_URL}: {backend}
      </Text>
      <Button
        title="View sample results"
        onPress={() => navigation.navigate('Results', { scanId: 'sample' })}
      />
    </StubScreen>
  );
}
