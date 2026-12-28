// The scan sheet, opened by the raised Scan button: three ways in, tips for a good photo, and
// the latest scan. The tips show here, before the camera opens, because the phone's own
// camera can't show them.

import { Pressable, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import Icon, { type IconName } from '../components/Icon';
import LabelSwatch from '../components/LabelSwatch';
import { ErrorText, IconButton, Muted, SectionTitle, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { useScanActions } from '../hooks/useScanActions';
import { shortDate } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { colors, space } from '../theme';

function Option({
  icon,
  title,
  subtitle,
  primary = false,
  onPress,
  testID,
}: {
  icon: IconName;
  title: string;
  subtitle: string;
  primary?: boolean;
  onPress: () => void;
  testID: string;
}) {
  const fg = primary ? colors.onPrimary : colors.text;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${title}. ${subtitle}`}
      onPress={onPress}
      testID={testID}
      style={({ pressed }) => [styles.option, primary && styles.optionPrimary, pressed && styles.pressed]}
    >
      <View style={[styles.optionIcon, primary && styles.optionIconPrimary]}>
        <Icon name={icon} size={26} color={primary ? colors.onPrimary : colors.primary} />
      </View>
      <View style={styles.optionText}>
        <Txt variant="headline" color={fg}>
          {title}
        </Txt>
        <Txt variant="footnote" color={primary ? colors.onPrimaryMuted : colors.textMuted}>
          {subtitle}
        </Txt>
      </View>
      <Icon name="chevron" color={fg} />
    </Pressable>
  );
}

function Tip({ icon, text }: { icon: IconName; text: string }) {
  return (
    <View style={styles.tip}>
      <Icon name={icon} size={26} color={colors.textOnTint} />
      <Txt variant="caption" color={colors.textOnTint} center>
        {text}
      </Txt>
    </View>
  );
}

export default function ScanSheetScreen({ navigation }: RootStackScreenProps<'ScanSheet'>) {
  const { takePhoto, choosePhoto, typeList, error } = useScanActions({ replace: true });
  const scans = useCachedResource('scans', api.listScans);
  const latest = scans.data?.[0];

  return (
    <View style={styles.sheet} testID="scan-sheet">
      <View style={styles.header}>
        <Txt variant="title" style={styles.title} accessibilityRole="header">
          Read a label
        </Txt>
        <IconButton icon="close" label="Close" onPress={() => navigation.goBack()} />
      </View>
      <Option
        primary
        icon="camera"
        title="Take a photo"
        subtitle="Opens your camera"
        onPress={takePhoto}
        testID="scan-take-photo"
      />
      <Option icon="photo" title="Choose a photo" subtitle="From your library" onPress={choosePhoto} testID="scan-choose-photo" />
      <Option
        icon="type"
        title="Type or paste the list"
        subtitle="Copied from a website? Paste it."
        onPress={typeList}
        testID="scan-type"
      />
      <ErrorText>{error}</ErrorText>
      <View style={styles.tips}>
        <SectionTitle>For a good read</SectionTitle>
        <View style={styles.tipRow}>
          <Tip icon="frame" text="Fill the frame with the list" />
          <Tip icon="focus" text="Tap to focus, keep it sharp" />
          <Tip icon="bulb" text="Good light, no glare" />
        </View>
      </View>
      {latest ? (
        <View style={styles.recent}>
          <SectionTitle>Recent</SectionTitle>
          <Pressable
            accessibilityRole="button"
            onPress={() => navigation.replace('Results', { scanId: latest.id })}
            style={({ pressed }) => [styles.recentRow, pressed && styles.pressed]}
          >
            <LabelSwatch text={latest.raw_text} height={44} fontSize={5} paddingTop={5} borderRadius={12} style={styles.thumb} />
            <View style={styles.optionText}>
              <Txt variant="headline">{`Scan · ${shortDate(new Date(latest.created_at))}`}</Txt>
              <Muted>{latest.input_method === 'typed' ? 'Typed list' : 'Photo'}</Muted>
            </View>
            <Icon name="chevron" />
          </Pressable>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  sheet: { backgroundColor: colors.bg, paddingHorizontal: space.gutter, paddingTop: space.md, paddingBottom: space.xxl, gap: space.sm },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  title: { fontSize: 28, lineHeight: 32 },
  option: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    minHeight: 64,
    paddingVertical: space.sm,
    paddingHorizontal: space.md,
    borderRadius: 20,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.lineOption,
  },
  optionPrimary: { backgroundColor: colors.primary, borderColor: colors.primary },
  optionIcon: {
    width: 44,
    height: 44,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.primarySoft,
  },
  optionIconPrimary: { backgroundColor: colors.onPrimaryFill },
  optionText: { flex: 1, gap: 2 },
  tips: { gap: 10, padding: 14, borderRadius: 20, backgroundColor: colors.sand },
  tipRow: { flexDirection: 'row', gap: 6 },
  tip: { flex: 1, alignItems: 'center', gap: 6 },
  recent: { gap: 6 },
  recentRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 52 },
  thumb: { width: 44, paddingHorizontal: 5 },
  pressed: { opacity: 0.7 },
});

