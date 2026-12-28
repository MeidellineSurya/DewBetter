// Small building blocks shared by every screen: text, page layout, cards, buttons, chips,
// pills, banners, rows and fields. Their look comes from src/theme.ts.

import React, { type ReactNode, useState } from 'react';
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
  type StyleProp,
  type TextProps,
  View,
  type ViewStyle,
} from 'react-native';
import { type Edge, SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';

import { colors, fonts, radius, space, touch, type, type TypeVariant } from '../theme';
import Icon, { type IconName } from './Icon';

// --- text ------------------------------------------------------------------------------------

type TxtProps = TextProps & { variant?: TypeVariant; color?: string; center?: boolean };

/** Text in one of the type scale's styles. It grows with iOS Dynamic Type, up to each style's limit. */
export function Txt({ variant = 'body', color = colors.text, center, style, ...rest }: TxtProps) {
  const token = type[variant];
  return (
    <Text
      maxFontSizeMultiplier={'maxScale' in token ? token.maxScale : undefined}
      style={[token.style, { color }, center && { textAlign: 'center' }, style]}
      {...rest}
    />
  );
}

/** A screen's main heading, in the serif display face. */
export function Heading({ children, size = 'display' }: { children: ReactNode; size?: 'displayXL' | 'display' | 'title' }) {
  return (
    <Txt variant={size} accessibilityRole="header">
      {children}
    </Txt>
  );
}

/** The small uppercase mono label above a section, e.g. "FOR YOUR SKIN". */
export function SectionTitle({ children, color = colors.textMuted }: { children: ReactNode; color?: string }) {
  return (
    <Txt variant="label" color={color} accessibilityRole="header" style={styles.sectionTitle}>
      {children}
    </Txt>
  );
}

export function Muted({ children, style }: { children: ReactNode; style?: TextProps['style'] }) {
  return (
    <Txt variant="footnote" color={colors.textMuted} style={style}>
      {children}
    </Txt>
  );
}

export function ErrorText({ children }: { children: ReactNode }) {
  return children ? (
    <Txt variant="footnote" color={colors.avoid} accessibilityLiveRegion="polite">
      {children}
    </Txt>
  ) : null;
}

// --- page layout -----------------------------------------------------------------------------

type ScreenProps = {
  children: ReactNode;
  // Pull-to-refresh. The spinner shows until the returned promise settles.
  onRefresh?: () => Promise<unknown>;
  // Which edges keep clear of the status bar and home indicator. Screens drawn under a
  // full-bleed header (a label swatch) pass [] and handle the top themselves.
  edges?: Edge[];
  // Full-width content above the padded page, e.g. a label swatch.
  header?: ReactNode;
  // A bar pinned to the bottom, e.g. "Save as a product".
  footer?: ReactNode;
  contentStyle?: ViewStyle;
  scrollRef?: React.Ref<React.ComponentRef<typeof ScrollView>>;
  testID?: string;
};

/** A scrollable page on the ivory ground, with the standard 20pt gutter. */
export function Screen({
  children,
  onRefresh,
  edges = ['top'],
  header,
  footer,
  contentStyle,
  scrollRef,
  testID,
}: ScreenProps) {
  // Only a pull shows the spinner. Background refreshes (after a save, say) update the data
  // quietly instead of pushing the page down.
  const [pulling, setPulling] = useState(false);
  // Screens drawn under the status bar (a full-bleed swatch header) get a solid strip behind
  // it once the page scrolls, so text never runs under the clock.
  const insets = useSafeAreaInsets();
  const underStatusBar = !edges.includes('top');
  const [scrolled, setScrolled] = useState(false);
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
    <SafeAreaView style={styles.screen} edges={[...edges, 'left', 'right']} testID={testID}>
      <ScrollView
        ref={scrollRef}
        contentContainerStyle={footer ? styles.scrollWithFooter : styles.scroll}
        // Buttons work on the first tap while the keyboard is up, and scrolling puts it away.
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        onScroll={underStatusBar ? (event) => setScrolled(event.nativeEvent.contentOffset.y > 24) : undefined}
        scrollEventThrottle={underStatusBar ? 32 : undefined}
        refreshControl={
          onRefresh ? (
            <RefreshControl refreshing={pulling} onRefresh={pull} tintColor={colors.primary} />
          ) : undefined
        }
      >
        {header}
        <View style={[styles.screenContent, contentStyle]}>{children}</View>
      </ScrollView>
      {underStatusBar && scrolled ? <View style={[styles.statusStrip, { height: insets.top }]} /> : null}
      {footer ? <View style={styles.footer}>{footer}</View> : null}
    </SafeAreaView>
  );
}

/** Back (or close) on the left, an optional title, an optional action on the right. */
export function TopBar({
  onBack,
  icon = 'back',
  title,
  right,
  onTint = false,
}: {
  onBack?: () => void;
  icon?: 'back' | 'close';
  title?: string;
  right?: ReactNode;
  onTint?: boolean; // drawn over a label swatch: the buttons get a light disc
}) {
  return (
    <View style={styles.topBar}>
      {onBack ? (
        <IconButton
          icon={icon}
          label={icon === 'close' ? 'Close' : 'Back'}
          onPress={onBack}
          disc={onTint}
          testID="top-bar-back"
        />
      ) : (
        <View style={styles.topBarSpacer} />
      )}
      {title ? (
        <Txt variant="footnote" color={colors.textMuted} numberOfLines={1} style={styles.topBarTitle}>
          {title}
        </Txt>
      ) : null}
      <View style={styles.topBarRight}>{right}</View>
    </View>
  );
}

/** A 44pt round button showing only an icon. It always has a spoken label. */
export function IconButton({
  icon,
  label,
  onPress,
  disc = false,
  color = colors.text,
  testID,
}: {
  icon: IconName;
  label: string;
  onPress: () => void;
  disc?: boolean;
  color?: string;
  testID?: string;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      hitSlop={4}
      testID={testID}
      style={({ pressed }) => [styles.iconButton, disc && styles.iconButtonDisc, pressed && styles.pressed]}
    >
      <Icon name={icon} color={color} />
    </Pressable>
  );
}

// --- cards -------------------------------------------------------------------------------------

export type Tone = 'avoid' | 'caution' | 'know' | 'clash' | 'am' | 'pm' | 'ok' | 'neutral' | 'primary';

/** Background, text and border colours for each tone. */
export const toneColors: Record<Tone, { fg: string; bg: string; line: string }> = {
  avoid: { fg: colors.avoid, bg: colors.avoidSoft, line: colors.avoidLine },
  caution: { fg: colors.caution, bg: colors.cautionSoft, line: colors.cautionLine },
  know: { fg: colors.know, bg: colors.knowSoft, line: colors.knowSoft },
  clash: { fg: colors.clash, bg: colors.clashSoft, line: colors.clashLine },
  am: { fg: colors.am, bg: colors.amSoft, line: colors.amSoft },
  pm: { fg: colors.pm, bg: colors.pmSoft, line: colors.pmSoft },
  ok: { fg: colors.primary, bg: colors.primarySoft, line: colors.primarySoft },
  neutral: { fg: colors.text, bg: colors.sand, line: colors.line },
  primary: { fg: colors.onPrimary, bg: colors.primary, line: colors.primary },
};

type CardProps = {
  children: ReactNode;
  tone?: Tone | 'plain';
  dashed?: boolean; // for DewBetter's own reasoning, and things not built yet
  onPress?: () => void;
  style?: StyleProp<ViewStyle>;
  accessibilityLabel?: string;
  testID?: string;
};

/** A rounded white card, or a tinted one in a flag level's colours. */
export function Card({ children, tone = 'plain', dashed, onPress, style, accessibilityLabel, testID }: CardProps) {
  const tint = tone === 'plain' ? null : toneColors[tone];
  const cardStyle = [
    styles.card,
    tint && { backgroundColor: tint.bg, borderColor: tint.line },
    dashed && styles.cardDashed,
    style,
  ];
  if (!onPress) {
    return (
      <View style={cardStyle} testID={testID}>
        {children}
      </View>
    );
  }
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      onPress={onPress}
      testID={testID}
      style={({ pressed }) => [cardStyle, pressed && styles.pressed]}
    >
      {children}
    </Pressable>
  );
}

// --- buttons and inputs ------------------------------------------------------------------------

type ButtonVariant = 'primary' | 'secondary' | 'danger' | 'ghost' | 'light' | 'outlineLight';

type ButtonProps = {
  title: string;
  onPress: () => void;
  variant?: ButtonVariant; // light and outlineLight sit on the fern welcome screen
  size?: 'md' | 'sm';
  icon?: IconName;
  loading?: boolean;
  disabled?: boolean;
  testID?: string; // for end-to-end tests (mobile/e2e/)
  style?: StyleProp<ViewStyle>;
  accessibilityLabel?: string;
};

const buttonColors: Record<ButtonVariant, { bg: string; fg: string; border?: string }> = {
  primary: { bg: colors.primary, fg: colors.onPrimary },
  secondary: { bg: colors.surface, fg: colors.text, border: colors.lineStrong },
  danger: { bg: colors.surface, fg: colors.avoid, border: colors.avoidLine },
  ghost: { bg: 'transparent', fg: colors.primary },
  light: { bg: colors.bg, fg: colors.text },
  outlineLight: { bg: 'transparent', fg: colors.bg, border: colors.outlineOnPrimary },
};

export function Button({
  title,
  onPress,
  variant = 'primary',
  size = 'md',
  icon,
  loading,
  disabled,
  testID,
  style,
  accessibilityLabel,
}: ButtonProps) {
  const inactive = disabled || loading;
  const palette = buttonColors[variant];
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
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
        size === 'sm' && styles.buttonSmall,
        { backgroundColor: palette.bg },
        palette.border ? { borderWidth: 1, borderColor: palette.border } : null,
        disabled && !loading && styles.buttonDisabled,
        pressed && styles.pressed,
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={palette.fg} />
      ) : (
        <>
          {icon ? <Icon name={icon} color={disabled ? colors.textMuted : palette.fg} /> : null}
          <Txt
            variant="callout"
            color={disabled ? colors.textMuted : palette.fg}
            style={size === 'md' && styles.buttonText}
            numberOfLines={1}
            adjustsFontSizeToFit // a long label, e.g. "All 19 ingredients", shrinks a little rather than wrap
            minimumFontScale={0.85}
          >
            {title}
          </Txt>
        </>
      )}
    </Pressable>
  );
}

/** A text link: primary-coloured, at least 44pt tall. */
export function LinkButton({
  title,
  onPress,
  icon,
  color = colors.primary,
  testID,
}: {
  title: string;
  onPress: () => void;
  icon?: IconName;
  color?: string;
  testID?: string;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      testID={testID}
      style={({ pressed }) => [styles.link, pressed && styles.pressed]}
    >
      {icon ? <Icon name={icon} size={15} color={color} /> : null}
      <Txt variant="footnote" color={color} style={styles.linkText}>
        {title}
      </Txt>
    </Pressable>
  );
}

type FieldProps = TextInputProps & {
  label: string;
  hint?: string; // after the label, e.g. "(optional)"
  help?: ReactNode;
  error?: string;
};

export function TextField({ label, hint, help, error, style, secureTextEntry, ...input }: FieldProps) {
  const [revealed, setRevealed] = useState(false);
  return (
    <View style={styles.field}>
      <Txt variant="footnote" style={styles.fieldLabel}>
        {label}
        {hint ? <Txt variant="footnote" color={colors.textMuted} style={styles.fieldHint}>{` ${hint}`}</Txt> : null}
      </Txt>
      <View>
        <TextInput
          placeholderTextColor={colors.textSubtle}
          // Single-line fields close the keyboard on Return. Multiline ones need Return for new lines.
          returnKeyType={input.multiline ? 'default' : 'done'}
          accessibilityLabel={label}
          secureTextEntry={secureTextEntry && !revealed}
          style={[
            styles.input,
            input.multiline && styles.inputMultiline,
            secureTextEntry && styles.inputWithButton,
            error ? styles.inputError : null,
            style,
          ]}
          {...input}
        />
        {secureTextEntry ? (
          <View style={styles.inputButton}>
            <IconButton
              icon="eye"
              label={revealed ? 'Hide password' : 'Show password'}
              color={colors.textMuted}
              onPress={() => setRevealed(!revealed)}
            />
          </View>
        ) : null}
      </View>
      {error ? <ErrorText>{error}</ErrorText> : null}
      {typeof help === 'string' ? <Muted>{help}</Muted> : help}
    </View>
  );
}

type ChipProps = {
  label: string;
  selected: boolean;
  onPress: () => void;
  icon?: IconName;
  // choice: a soft fern fill and a check when selected (profile answers).
  // filter: solid ink when selected (shelf filters).
  variant?: 'choice' | 'filter';
  role?: 'checkbox' | 'radio';
  testID?: string;
};

/** A 44pt selectable chip. Selected shows as a fill plus a check, never colour alone. */
export function Chip({ label, selected, onPress, icon, variant = 'choice', role = 'checkbox', testID }: ChipProps) {
  const filterOn = variant === 'filter' && selected;
  const choiceOn = variant === 'choice' && selected;
  const fg = filterOn ? colors.onPrimary : choiceOn ? colors.primary : colors.text;
  return (
    <Pressable
      accessibilityRole={role}
      accessibilityState={{ checked: selected }}
      accessibilityLabel={label}
      onPress={onPress}
      testID={testID}
      style={({ pressed }) => [
        styles.chip,
        choiceOn && styles.chipChoiceOn,
        filterOn && styles.chipFilterOn,
        pressed && styles.pressed,
      ]}
    >
      {choiceOn ? <Icon name="check" size={16} color={fg} /> : icon ? <Icon name={icon} size={16} color={fg} /> : null}
      <Txt variant="callout" color={fg}>
        {label}
      </Txt>
    </Pressable>
  );
}

export function ChipRow({ children, wrap = true }: { children: ReactNode; wrap?: boolean }) {
  return <View style={[styles.chipRow, !wrap && styles.chipRowNoWrap]}>{children}</View>;
}

/** Two to four mutually exclusive options in a sand track, e.g. Yes / No. */
export function Segmented<T extends string>({
  options,
  value,
  onChange,
  accessibilityLabel,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  accessibilityLabel: string;
}) {
  return (
    <View style={styles.segment} accessibilityRole="radiogroup" accessibilityLabel={accessibilityLabel}>
      {options.map((option) => {
        const on = option.value === value;
        return (
          <Pressable
            key={option.value}
            accessibilityRole="radio"
            accessibilityState={{ checked: on }}
            accessibilityLabel={option.label}
            onPress={() => onChange(option.value)}
            style={[styles.segmentOption, on && styles.segmentOptionOn]}
          >
            <Txt variant="callout">{option.label}</Txt>
          </Pressable>
        );
      })}
    </View>
  );
}

// --- pills and banners -------------------------------------------------------------------------

/** A small rounded label: a flag level, a time of day, a count. Spoken as its words. */
export function Pill({
  tone = 'neutral',
  icon,
  children,
  size = 'md',
  onPress,
  style,
  accessibilityLabel,
}: {
  tone?: Tone | 'white';
  icon?: IconName;
  children?: ReactNode;
  size?: 'sm' | 'md' | 'lg';
  onPress?: () => void;
  style?: StyleProp<ViewStyle>;
  accessibilityLabel?: string;
}) {
  const palette = tone === 'white' ? { fg: colors.text, bg: colors.surface } : toneColors[tone];
  const content = (
    <>
      {icon ? <Icon name={icon} size={size === 'lg' ? 16 : 14} color={palette.fg} /> : null}
      {children !== undefined ? (
        <Txt
          variant="caption"
          color={palette.fg}
          style={[size === 'sm' && styles.pillTextSmall, size === 'lg' && styles.pillTextLarge]}
        >
          {children}
        </Txt>
      ) : null}
    </>
  );
  const pillStyle = [styles.pill, styles[`pill_${size}`], { backgroundColor: palette.bg }, style];
  if (onPress) {
    return (
      <Pressable accessibilityRole="button" accessibilityLabel={accessibilityLabel} onPress={onPress} style={pillStyle}>
        {content}
      </Pressable>
    );
  }
  return (
    <View style={pillStyle} accessible accessibilityLabel={accessibilityLabel}>
      {content}
    </View>
  );
}

type BannerTone = 'info' | 'warn' | 'clash' | 'error' | 'offline' | 'ok';

const bannerStyles: Record<BannerTone, { bg: string; fg: string; icon: IconName }> = {
  info: { bg: colors.sand, fg: colors.textOnTint, icon: 'info' },
  warn: { bg: colors.cautionSoft, fg: colors.cautionText, icon: 'caution' },
  clash: { bg: colors.clashSoft, fg: colors.clash, icon: 'clash' },
  error: { bg: colors.avoidSoft, fg: colors.avoid, icon: 'info' },
  offline: { bg: colors.toast, fg: colors.onPrimary, icon: 'wifiOff' },
  ok: { bg: colors.primarySoft, fg: colors.primary, icon: 'check' },
};

/** A message across the page: a reading note, a fallback warning, the offline notice. */
export function Banner({
  tone,
  title,
  children,
  icon,
}: {
  tone: BannerTone;
  title?: string;
  children?: ReactNode;
  icon?: IconName;
}) {
  const palette = bannerStyles[tone];
  return (
    <View style={[styles.banner, { backgroundColor: palette.bg }]} accessibilityRole="summary">
      <Icon name={icon ?? palette.icon} color={palette.fg} />
      <View style={styles.bannerText}>
        {title ? (
          <Txt variant="headline" color={palette.fg} style={styles.bannerTitle}>
            {title}
          </Txt>
        ) : null}
        {children ? (
          <Txt variant="footnote" color={palette.fg}>
            {children}
          </Txt>
        ) : null}
      </View>
    </View>
  );
}

// --- rows ------------------------------------------------------------------------------------

/** A row that opens something: a title, an optional subtitle, and a chevron. */
export function ListRow({
  title,
  subtitle,
  leading,
  trailing,
  onPress,
  grouped = false,
  danger = false,
  chevron = true,
  testID,
}: {
  title: string;
  subtitle?: string;
  leading?: ReactNode;
  trailing?: ReactNode;
  onPress?: () => void;
  grouped?: boolean; // inside a Card with other rows: no own background, a divider instead
  danger?: boolean;
  chevron?: boolean;
  testID?: string;
}) {
  const body = (
    <>
      {leading}
      <View style={styles.rowText}>
        <Txt variant="callout" color={danger ? colors.avoid : colors.text} numberOfLines={2}>
          {title}
        </Txt>
        {subtitle ? <Muted>{subtitle}</Muted> : null}
      </View>
      {trailing}
      {onPress && chevron ? <Icon name="chevron" size={16} color={colors.textMuted} /> : null}
    </>
  );
  const rowStyle = grouped ? styles.rowGrouped : styles.row;
  if (!onPress) return <View style={rowStyle}>{body}</View>;
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      testID={testID}
      style={({ pressed }) => [rowStyle, pressed && styles.pressed]}
    >
      {body}
    </Pressable>
  );
}

// --- empty and loading -------------------------------------------------------------------------

/** What a screen is for, and the one action that fills it. */
export function EmptyState({
  art,
  title,
  body,
  action,
}: {
  art?: ReactNode;
  title: string;
  body: string;
  action?: ReactNode;
}) {
  return (
    <View style={styles.empty}>
      {art}
      <Heading size="title">{title}</Heading>
      <Txt variant="footnote" color={colors.textOnTint}>
        {body}
      </Txt>
      {action}
    </View>
  );
}

/** A grey block in the shape of content that is still loading, so nothing jumps when it arrives. */
export function Skeleton({ height, width = '100%', round = false }: { height: number; width?: number | `${number}%`; round?: boolean }) {
  return <View style={[styles.skeleton, { height, width }, round && { borderRadius: radius.pill }]} />;
}

const styles = StyleSheet.create({
  sectionTitle: { marginTop: space.xxs },
  screen: { flex: 1, backgroundColor: colors.bg },
  scroll: { paddingBottom: space.huge },
  scrollWithFooter: { paddingBottom: 120 },
  screenContent: { paddingHorizontal: space.gutter, paddingTop: space.xs, gap: space.sm },
  statusStrip: { position: 'absolute', top: 0, left: 0, right: 0, backgroundColor: colors.statusStrip },
  footer: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    flexDirection: 'row',
    gap: space.xs,
    paddingHorizontal: space.md,
    paddingTop: space.sm,
    paddingBottom: space.xxl,
    backgroundColor: colors.bg,
  },
  topBar: { flexDirection: 'row', alignItems: 'center', minHeight: touch.min, gap: space.xxs },
  topBarSpacer: { width: touch.min },
  topBarTitle: { flex: 1 },
  topBarRight: { marginLeft: 'auto', flexDirection: 'row', alignItems: 'center' },
  iconButton: {
    width: touch.min,
    height: touch.min,
    borderRadius: radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
  },
  iconButtonDisc: { backgroundColor: colors.iconDisc },
  pressed: { opacity: 0.7 },
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.line,
    padding: space.card,
    gap: space.xs,
  },
  cardDashed: { borderStyle: 'dashed', borderColor: colors.lineDashed, backgroundColor: 'transparent' },
  button: {
    minHeight: 50,
    borderRadius: radius.pill,
    paddingHorizontal: 22,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.xs,
  },
  buttonSmall: { minHeight: touch.min, paddingHorizontal: space.md },
  buttonText: { fontSize: 16 },
  buttonDisabled: { backgroundColor: colors.buttonDisabled, borderColor: colors.buttonDisabled },
  link: { minHeight: touch.min, flexDirection: 'row', alignItems: 'center', gap: 6, alignSelf: 'flex-start' },
  linkText: { fontFamily: fonts.semibold },
  field: { gap: 6 },
  fieldLabel: { fontFamily: fonts.semibold },
  fieldHint: { fontFamily: fonts.regular },
  input: {
    minHeight: 50,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.lineStrong,
    borderRadius: radius.md,
    paddingHorizontal: 14,
    fontFamily: fonts.regular,
    fontSize: 16,
    color: colors.text,
  },
  inputMultiline: { minHeight: 120, paddingTop: 14, textAlignVertical: 'top' },
  inputWithButton: { paddingRight: 52 },
  inputError: { borderColor: colors.caution, borderWidth: 1.5 },
  inputButton: { position: 'absolute', right: 3, top: 3 },
  chipRow: { flexDirection: 'row', flexWrap: 'wrap', gap: space.xs },
  chipRowNoWrap: { flexWrap: 'nowrap' },
  chip: {
    minHeight: touch.min,
    paddingHorizontal: space.md,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.lineStrong,
    backgroundColor: colors.surface,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  chipChoiceOn: { backgroundColor: colors.primarySoft, borderColor: colors.primary },
  chipFilterOn: { backgroundColor: colors.text, borderColor: colors.text },
  segment: {
    flexDirection: 'row',
    gap: space.xxs,
    backgroundColor: colors.sand,
    borderRadius: radius.pill,
    padding: space.xxs,
  },
  segmentOption: {
    flex: 1,
    minHeight: touch.min,
    borderRadius: radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
  },
  segmentOptionOn: {
    backgroundColor: colors.surface,
    shadowColor: colors.text,
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.15,
    shadowRadius: 3,
    elevation: 1,
  },
  pill: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: 5,
    borderRadius: radius.pill,
  },
  pill_sm: { minHeight: 20, paddingHorizontal: 7 },
  pill_md: { minHeight: 24, paddingHorizontal: 9, paddingVertical: 2 },
  pill_lg: { minHeight: 30, paddingHorizontal: 11 },
  pillTextSmall: { fontSize: 11 },
  pillTextLarge: { fontSize: 13 },
  banner: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 10,
    borderRadius: radius.md,
    paddingVertical: 10,
    paddingHorizontal: space.sm,
  },
  bannerText: { flex: 1, gap: 2 },
  bannerTitle: { fontSize: 14 },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: 52,
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    paddingVertical: 10,
    paddingHorizontal: space.sm,
  },
  rowGrouped: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    minHeight: 52,
    paddingVertical: space.xxs,
    borderBottomWidth: 1,
    borderBottomColor: colors.lineFaint,
  },
  rowText: { flex: 1, gap: 2 },
  empty: {
    backgroundColor: colors.bg,
    borderRadius: radius.xl,
    padding: space.lg,
    gap: 10,
    alignItems: 'flex-start',
    borderWidth: 1,
    borderColor: colors.line,
  },
  skeleton: { backgroundColor: colors.skeleton, borderRadius: 10 },
});
