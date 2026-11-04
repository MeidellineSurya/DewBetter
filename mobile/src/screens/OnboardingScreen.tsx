import { Button } from 'react-native';

import StubScreen from '../components/StubScreen';
import type { RootStackScreenProps } from '../navigation/types';

export default function OnboardingScreen({ navigation }: RootStackScreenProps<'Onboarding'>) {
  return (
    <StubScreen
      title="Tell us about your skin"
      builtIn="Phase 8"
      description="Skin type, sensitivities and known ingredient reactions will be collected here and saved to your profile (API in Phase 3)."
    >
      {/* replace, not navigate: the back button shouldn't return to onboarding. */}
      <Button title="Get started" onPress={() => navigation.replace('MainTabs', { screen: 'Scan' })} />
    </StubScreen>
  );
}
