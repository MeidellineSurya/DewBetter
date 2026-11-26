// Onboarding, step 2: the skin profile, right after creating an account.
// Saving creates the profile, which moves the app on to the main tabs (App.tsx).

import ProfileForm from '../components/ProfileForm';
import { Heading, Muted, Screen } from '../components/ui';

export default function ProfileSetupScreen() {
  return (
    <Screen safeTop>
      <Heading>About your skin</Heading>
      <Muted>
        This tailors the flags on every label you scan, for example a caution about fragrance if
        your skin is sensitive. You can change it any time on the Profile tab.
      </Muted>
      <ProfileForm submitTitle="Continue" />
    </Screen>
  );
}
