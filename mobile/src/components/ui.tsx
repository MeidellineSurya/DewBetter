// Small building blocks shared by every screen: buttons, text fields, cards, chips, banners.

import { type ReactNode, useState } from 'react';
import {
  ActivityIndicator,
  Keyboard,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  type TextInputProps,
  View,
  type ViewStyle,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { colors, radius, space, type } from '../theme';

// --- page layout ---------------------------------------------------------------------------

type ScreenProps = {
  children: ReactNode;
  // Pull-to-refresh. The spinner shows until the returned promise settles.
  onRefresh?: () => Promise<unknown>;
  // Screens under a header already sit below the status bar; full-screen ones don't.
  safeTop?: boolean;
};

/** A scrollable page with the app's background and padding, and optional pull-to-refresh. */
export function Screen({ children, onRefresh, safeTop = false }: ScreenProps) {
  // Only a pull shows the spinner. Background refreshes (after a save, say) update the data
  // quietly instead of pushing the page down.
  const [pulling, setPulling] = useState(false);
  async function pull() {
    if (!onRefresh) return;
    setPulling(true);
    try {
      await onRefresh();
    } finally {
      setPulling(false);
    }
  }

  return (
    <SafeAreaView style={styles.screen} edges={safeTop ? ['top', 'left', 'right'] : ['left', 'right']}>
      <ScrollView
        contentContainerStyle={styles.screenContent}
        // Buttons work on the first tap while the keyboard is up, and scrolling puts it away.
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        refreshControl={
          onRefresh ? <RefreshControl refreshing={pulling} onRefresh={pull} /> : undefined
        }
      >
        {children}
      </ScrollView>
    </SafeAreaView>
  );
}

export function Heading({ children }: { children: ReactNode }) {
  return <Text style={styles.heading}>{children}</Text>;
}

export function SectionTitle({ children }: { children: ReactNode }) {
  return <Text style={styles.sectionTitle}>{children}</Text>;
}

export function Muted({ children, style }: { children: ReactNode; style?: object }) {
  return <Text style={[styles.muted, style]}>{children}</Text>;
}

export function Card({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

// --- buttons and inputs --------------------------------------------------------------------

type ButtonProps = {
  title: string;
  onPress: () => void;
  variant?: 'primary' | 'secondary' | 'danger';
  loading?: boolean;
  disabled?: boolean;
  testID?: string; // for end-to-end tests (mobile/e2e/)
};

export function Button({ title, onPress, variant = 'primary', loading, disabled, testID }: ButtonProps) {
  const inactive = disabled || loading;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: inactive, busy: loading }}
      testID={testID}
      onPress={() => {
        // Pressing a button means the typing is done. Without this, the keyboard stays up and
        // can cover the result, such as an error message under the button.
        Keyboard.dismiss();
        onPress();
      }}
      disabled={inactive}
      style={({ pressed }) => [
        styles.button,
        styles[`button_${variant}`],
        (pressed || inactive) && styles.buttonDimmed,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={variant === 'primary' ? colors.onPrimary : colors.primary} />
      ) : (
        <Text style={[styles.buttonText, styles[`buttonText_${variant}`]]}>{title}</Text>
      )}
    </Pressable>
  );
}

type FieldProps = TextInputProps & { label: string; help?: string };

export function TextField({ label, help, style, ...input }: FieldProps) {
  return (
    <View style={styles.field}>
      <Text style={styles.fieldLabel}>{label}</Text>
      <TextInput
        placeholderTextColor={colors.muted}
        // Single-line fields close the keyboard on Return. Multiline ones need Return for new lines.
        returnKeyType={input.multiline ? 'default' : 'done'}
        style={[styles.input, input.multiline && styles.inputMultiline, style]}
        {...input}
      />
      {help ? <Text style={styles.fieldHelp}>{help}</Text> : null}
    </View>
  );
}

type ChipProps = { label: string; selected: boolean; onPress: () => void };

export function Chip({ label, selected, onPress }: ChipProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected }}
      onPress={onPress}
      style={[styles.chip, selected && styles.chipSelected]}
    >
      <Text style={[styles.chipText, selected && styles.chipTextSelected]}>{label}</Text>
    </Pressable>
  );
}

export function ChipRow({ children }: { children: ReactNode }) {
  return <View style={styles.chipRow}>{children}</View>;
}

// --- messages ------------------------------------------------------------------------------

type Tone = 'warning' | 'caution' | 'info' | 'ok';

export function Banner({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <View style={[styles.banner, { backgroundColor: colors[`${tone}Soft`] }]}>
      <Text style={[styles.bannerText, { color: colors[tone] }]}>{children}</Text>
    </View>
  );
}

export function Pill({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <View style={[styles.pill, { backgroundColor: colors[`${tone}Soft`] }]}>
      <Text style={[styles.pillText, { color: colors[tone] }]}>{children}</Text>
    </View>
  );
}

export function ErrorText({ children }: { children: ReactNode }) {
  return children ? <Text style={styles.error}>{children}</Text> : null;
}

/** A row that opens something, with a title, an optional subtitle and a chevron. */
export function ListRow({
  title,
  subtitle,
  right,
  onPress,
}: {
  title: string;
  subtitle?: string;
  right?: ReactNode;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      style={({ pressed }) => [styles.row, pressed && styles.buttonDimmed]}
    >
      <View style={styles.rowText}>
        <Text style={styles.rowTitle} numberOfLines={1}>
          {title}
        </Text>
        {subtitle ? (
          <Text style={styles.muted} numberOfLines={2}>
            {subtitle}
          </Text>
        ) : null}
      </View>
      {right}
      {/* Decoration: screen readers already announce the row as a button. */}
      <Text style={styles.chevron} accessibilityElementsHidden importantForAccessibility="no">
        ›
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  screenContent: { padding: space.lg, gap: space.md, paddingBottom: space.xxl },
  heading: { fontSize: type.heading, fontWeight: '700', color: colors.text },
  sectionTitle: {
    fontSize: type.small,
    fontWeight: '700',
    color: colors.muted,
    textTransform: 'uppercase',
    letterSpacing: 0.6,
    marginTop: space.sm,
  },
  muted: { fontSize: type.small, color: colors.muted, lineHeight: 18 },
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    padding: space.lg,
    gap: space.sm,
  },
  button: {
    minHeight: 48,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.lg,
  },
  button_primary: { backgroundColor: colors.primary },
  button_secondary: { backgroundColor: colors.primarySoft },
  button_danger: { backgroundColor: colors.warningSoft },
  buttonDimmed: { opacity: 0.6 },
  buttonText: { fontSize: type.body, fontWeight: '600' },
  buttonText_primary: { color: colors.onPrimary },
  buttonText_secondary: { color: colors.primary },
  buttonText_danger: { color: colors.warning },
  field: { gap: space.xs },
  fieldLabel: { fontSize: type.label, fontWeight: '600', color: colors.text },
  fieldHelp: { fontSize: type.small, color: colors.muted },
  input: {
    minHeight: 46,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.sm,
    paddingHorizontal: space.md,
    fontSize: type.body,
    color: colors.text,
  },
  inputMultiline: { minHeight: 120, paddingTop: space.md, textAlignVertical: 'top' },
  chipRow: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: {
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  chipSelected: { backgroundColor: colors.primary, borderColor: colors.primary },
  chipText: { fontSize: type.label, color: colors.text },
  chipTextSelected: { color: colors.onPrimary, fontWeight: '600' },
  banner: { borderRadius: radius.sm, padding: space.md },
  bannerText: { fontSize: type.label, lineHeight: 20 },
  pill: {
    alignSelf: 'flex-start',
    borderRadius: radius.pill,
    paddingHorizontal: space.sm,
    paddingVertical: 2,
  },
  pillText: { fontSize: 12, fontWeight: '700' },
  error: { color: colors.warning, fontSize: type.label },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    paddingVertical: space.md,
    paddingHorizontal: space.lg,
  },
  rowText: { flex: 1, gap: 2 },
  rowTitle: { fontSize: type.body, fontWeight: '600', color: colors.text },
  chevron: { fontSize: 22, color: colors.muted },
});
