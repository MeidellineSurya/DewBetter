// The profile lens: what every scan is read for. The same object appears on You, at the end of
// onboarding and on Today, so people learn what their results are filtered through.

import { StyleSheet, View } from 'react-native';

import { lensItems } from '../lib/labels';
import { colors, radius, space } from '../theme';
import { Muted, Pill, Txt } from './ui';

type LensProfile = Parameters<typeof lensItems>[0];

export function LensPills({ profile, size = 'md' }: { profile: LensProfile; size?: 'sm' | 'md' }) {
  const items = lensItems(profile);
  return (
    <View style={styles.pills}>
      {items.map((item) =>
        item.avoid ? (
          <Pill key={`avoid-${item.label}`} tone="avoid" icon="avoid" size={size}>
            {item.label}
          </Pill>
        ) : (
          <Pill key={item.label} tone="white" size={size} style={styles.whitePill}>
            {item.label}
          </Pill>
        ),
      )}
    </View>
  );
}

export default function LensCard({
  profile,
  title = 'Your lens · every scan is read for',
  note,
}: {
  profile: LensProfile;
  title?: string;
  note?: string;
}) {
  const empty = lensItems(profile).length === 0;
  return (
    <View style={styles.card} accessible accessibilityLabel={`${title}: ${lensItems(profile).map((item) => item.label).join(', ') || 'nothing yet'}`}>
      <Txt variant="label" color={colors.primary}>
        {title}
      </Txt>
      {empty ? <Muted>Nothing yet: every flag that applies to everyone still shows.</Muted> : <LensPills profile={profile} />}
      {note ? <Muted>{note}</Muted> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  pills: { flexDirection: 'row', flexWrap: 'wrap', gap: 5 },
  whitePill: { borderWidth: 1, borderColor: colors.lineStrong },
  card: {
    borderRadius: radius.xl,
    borderWidth: 1.5,
    borderColor: colors.primary,
    paddingVertical: 14,
    paddingHorizontal: space.md,
    gap: space.xs,
    backgroundColor: colors.primaryWash,
  },
});
