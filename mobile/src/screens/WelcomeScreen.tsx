// The first screen: the one full-colour fern screen, the brand moment. The drop is a soft
// gradient orb, not a face or a skin illustration.

import { StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Svg, { Defs, RadialGradient, Rect, Stop } from 'react-native-svg';

import Icon from '../components/Icon';
import { Button, Txt } from '../components/ui';
import type { RootStackScreenProps } from '../navigation/types';
import { colors, fonts, space } from '../theme';

function Orb() {
  return (
    <View style={styles.art} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <View style={[styles.ring, styles.ringOuter]} />
      <View style={[styles.ring, styles.ringInner]} />
      <Svg width={184} height={184} viewBox="0 0 100 100">
        <Defs>
          <RadialGradient id="orb" cx="36%" cy="30%" r="70%">
            <Stop offset="0" stopColor="#FFFFFF" />
            <Stop offset="0.34" stopColor="#F4DFD8" />
            <Stop offset="0.75" stopColor="#B9D2C9" />
            <Stop offset="1" stopColor="#B9D2C9" stopOpacity="0" />
          </RadialGradient>
        </Defs>
        <Rect x="0" y="0" width="100" height="100" rx="50" fill="url(#orb)" />
      </Svg>
    </View>
  );
}

export default function WelcomeScreen({ navigation }: RootStackScreenProps<'Welcome'>) {
  return (
    <SafeAreaView style={styles.screen} edges={['top', 'bottom', 'left', 'right']} testID="welcome">
      <View style={styles.brand}>
        <Icon name="drop" size={26} color={colors.bg} />
        <Txt variant="title" color={colors.bg} style={styles.brandName}>
          DewBetter
        </Txt>
      </View>
      <Orb />
      <View style={styles.bottom}>
        <Txt variant="displayXL" color={colors.bg} style={styles.headline} accessibilityRole="header">
          {'Read the label.\n'}
          <Txt variant="displayXL" color={colors.bg} style={[styles.headline, styles.italic]}>
            See what matters to you.
          </Txt>
        </Txt>
        <Txt variant="body" color={colors.fernText}>
          Scan any ingredient list. We flag what’s relevant to your skin, and show the source for every point.
        </Txt>
        <Button title="Create an account" variant="light" onPress={() => navigation.navigate('CreateAccount')} testID="welcome-create" />
        <Button title="I already have one" variant="outlineLight" onPress={() => navigation.navigate('SignIn')} testID="welcome-sign-in" />
        <Txt variant="footnote" color="#C9DAD3" center>
          DewBetter explains ingredients using cited sources. It isn’t medical advice.
        </Txt>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.primary, paddingHorizontal: space.gutter },
  brand: { flexDirection: 'row', alignItems: 'center', gap: space.xs, paddingTop: space.xs },
  brandName: { fontSize: 26, lineHeight: 30 },
  art: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  ring: { position: 'absolute', borderRadius: 999, borderWidth: 1 },
  ringOuter: { width: 360, height: 360, borderColor: 'rgba(251,248,243,0.18)' },
  ringInner: { width: 260, height: 260, borderColor: 'rgba(251,248,243,0.28)' },
  bottom: { gap: 18, paddingBottom: space.md },
  headline: { fontSize: 46, lineHeight: 48 },
  italic: { fontFamily: fonts.displayItalic },
});
