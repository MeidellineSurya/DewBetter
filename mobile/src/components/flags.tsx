// Flags and never-together clashes, and the sources behind them. Flag text, reasons and
// sources come from the API (backend/app/ingredients/rules.toml), never from the app.

import { useNavigation } from '@react-navigation/native';
import type { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useState } from 'react';
import { LayoutAnimation, Pressable, StyleSheet, View } from 'react-native';

import type { FlagOut, FlagSeverity, InteractionKind } from '../api/types';
import { interactionLabel, severityLabel, shownBecauseLabel } from '../lib/labels';
import { parseCitation, shortTitle, type Source, sourceChipLabel } from '../lib/sources';
import type { RootStackParamList } from '../navigation/types';
import { colors, fonts, radius, space } from '../theme';
import Icon, { type IconName } from './Icon';
import { Muted, Pill, type Tone, toneColors, Txt } from './ui';

const LEVELS: Record<FlagSeverity, { tone: Tone; icon: IconName }> = {
  warning: { tone: 'avoid', icon: 'avoid' },
  caution: { tone: 'caution', icon: 'caution' },
  info: { tone: 'know', icon: 'know' },
};

export function levelOf(severity: FlagSeverity) {
  return LEVELS[severity];
}

export function clashIcon(kind: InteractionKind): IconName {
  return kind === 'avoid_same_session' ? 'clashTime' : 'clash';
}

/** A round icon disc in a level's colours. */
function Disc({ icon, tone }: { icon: IconName; tone: Tone | 'white' }) {
  const palette = tone === 'white' ? { bg: colors.surface, fg: colors.text } : toneColors[tone];
  return (
    <View style={[styles.disc, { backgroundColor: palette.bg }]}>
      <Icon name={icon} color={palette.fg} />
    </View>
  );
}

/** "AAD ↗": opens the source sheet with the full title and the link. */
export function SourceChip({ source, onTint = false }: { source: Source; onTint?: boolean }) {
  const navigation = useNavigation<NativeStackNavigationProp<RootStackParamList>>();
  const label = sourceChipLabel(source.url);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`Source: ${source.title}`}
      accessibilityHint="Shows the full title and a link"
      hitSlop={8}
      onPress={() => navigation.navigate('Source', source)}
      style={({ pressed }) => [styles.sourceChip, onTint && styles.sourceChipOnTint, pressed && styles.pressed]}
    >
      <Txt variant="inci" style={styles.sourceChipText}>{`${label} ↗`}</Txt>
    </Pressable>
  );
}

/** One source: its chip and its short title. */
function SourceLine({ source }: { source: Source }) {
  return (
    <View style={styles.sourceLine}>
      <SourceChip source={source} />
      <Muted style={styles.sourceTitle}>{shortTitle(source.title)}</Muted>
    </View>
  );
}

function toggle(setOpen: (open: boolean) => void, open: boolean) {
  LayoutAnimation.configureNext(LayoutAnimation.Presets.easeInEaseOut);
  setOpen(!open);
}

/**
 * A personalized flag. Collapsed to its level and title so several fit on screen; expanding it
 * shows the explanation, what triggered it, and its sources. One button for screen readers.
 */
export function FlagCard({
  flag,
  initiallyOpen = false,
  onIngredient,
}: {
  flag: FlagOut;
  initiallyOpen?: boolean;
  // Opens an ingredient's detail from "Found on the label", when it was recognised.
  onIngredient?: (name: string) => (() => void) | undefined;
}) {
  const navigation = useNavigation<NativeStackNavigationProp<RootStackParamList>>();
  const [open, setOpen] = useState(initiallyOpen);
  const level = LEVELS[flag.severity];
  const palette = toneColors[level.tone];
  return (
    <View style={[styles.card, open && { borderColor: palette.line }]}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={`${severityLabel(flag.severity)}: ${flag.title}`}
        onPress={() => toggle(setOpen, open)}
        style={styles.cardHeader}
        testID={`flag-${flag.code}`}
      >
        <Disc icon={level.icon} tone={level.tone} />
        <View style={styles.cardHeaderText}>
          <Txt variant="label" color={palette.fg}>
            {severityLabel(flag.severity)}
          </Txt>
          <Txt variant="headline">{flag.title}</Txt>
        </View>
        <Icon name={open ? 'up' : 'down'} color={colors.textMuted} />
      </Pressable>
      {open ? (
        <View style={styles.cardBody}>
          <Txt variant="body" style={styles.bodyText}>
            {flag.message}
          </Txt>
          {flag.ingredients.length ? (
            <View style={styles.found}>
              <Muted>Found on the label:</Muted>
              {flag.ingredients.map((name) => {
                const openDetail = onIngredient?.(name);
                return (
                  <Pill
                    key={name}
                    tone="neutral"
                    onPress={openDetail}
                    accessibilityLabel={openDetail ? `${name}: open its details` : name}
                  >
                    {openDetail ? `${name} ›` : name}
                  </Pill>
                );
              })}
            </View>
          ) : null}
          {!flag.shown_because.avoid_list ? (
            flag.shown_because.everyone ? (
              <Muted>Shown to everyone with this on the label.</Muted>
            ) : (
              // Lands on the profile, where the answers behind it can change.
              <Pressable
                accessibilityRole="button"
                onPress={() => navigation.navigate('EditProfile')}
                style={({ pressed }) => [styles.because, pressed && styles.pressed]}
              >
                <Icon name="me" size={15} color={colors.primary} />
                <Txt variant="footnote" color={colors.primary} style={styles.becauseText}>
                  {`Shown because: ${shownBecauseLabel(flag.shown_because)}`}
                </Txt>
                <Icon name="chevron" size={15} color={colors.primary} />
              </Pressable>
            )
          ) : null}
          {flag.sources.length ? (
            <View style={styles.sources}>
              <Muted>{flag.sources.length === 1 ? 'Source' : 'Sources'}</Muted>
              {flag.sources.map((source) => (
                <SourceLine key={source.url} source={source} />
              ))}
            </View>
          ) : (
            // An avoided ingredient: the person is the source.
            <View style={styles.found}>
              <Icon name="avoid" size={15} color={colors.avoid} />
              <Muted>Source: your avoid list</Muted>
            </View>
          )}
        </View>
      ) : null}
    </View>
  );
}

/**
 * Where DewBetter's rule goes further than its source, in a dashed box of its own so it's never
 * mistaken for what the source says.
 */
export function InterpretationNote({ kind, text }: { kind: InteractionKind; text: string }) {
  return (
    <View style={styles.note}>
      {kind === 'avoid_same_day' ? (
        <Txt variant="label" color={colors.primary}>
          Why we’re saying “separate days”
        </Txt>
      ) : null}
      <Txt variant="footnote" color={colors.textOnTint}>
        {text}
      </Txt>
    </View>
  );
}

type ClashCardProps = {
  kind: InteractionKind;
  otherProduct: string | null; // null: both ingredients are in this same list
  ingredients: string[];
  reason: string | null;
  interpretation: string | null;
  citation: string | null;
  initiallyOpen?: boolean;
};

/**
 * A never-together finding: which product, which two ingredients, why, and the source. Ink on
 * blush, calm rather than alarming: it changes how you use a product, not whether it's bad.
 */
export function ClashCard({
  kind,
  otherProduct,
  ingredients,
  reason,
  interpretation,
  citation,
  initiallyOpen = false,
}: ClashCardProps) {
  const [open, setOpen] = useState(initiallyOpen);
  const source = parseCitation(citation);
  const what = interactionLabel(kind);
  const title = otherProduct
    ? `${what} as ${otherProduct}`
    : `${what}: both are in this list`;
  return (
    <View style={[styles.card, styles.clashCard]}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={`${title}. ${ingredients.join(' and ')}`}
        onPress={() => toggle(setOpen, open)}
        style={styles.cardHeader}
      >
        <Disc icon={clashIcon(kind)} tone="white" />
        <View style={styles.cardHeaderText}>
          <Txt variant="headline">{title}</Txt>
          {ingredients.length ? (
            <Txt variant="inci" color={colors.textOnTint}>
              {ingredients.map((name) => name.toUpperCase()).join(' + ')}
            </Txt>
          ) : null}
        </View>
        <Icon name={open ? 'up' : 'down'} color={colors.textMuted} />
      </Pressable>
      {open ? (
        <View style={styles.cardBody}>
          {reason ? (
            <Txt variant="body" style={styles.bodyText}>
              {reason}
            </Txt>
          ) : (
            <Muted>You marked these yourself.</Muted>
          )}
          {interpretation ? <InterpretationNote kind={kind} text={interpretation} /> : null}
          {source ? <SourceLine source={source} /> : null}
        </View>
      ) : null}
    </View>
  );
}

/**
 * The product page's version: the clash comes first there, because it changes how the product
 * is used. Its kind and source sit on top, then the other product, the pair and the reason.
 */
export function ProductClashCard({
  kind,
  otherProduct,
  ingredients,
  reason,
  interpretation,
  citation,
}: Omit<ClashCardProps, 'initiallyOpen'> & { otherProduct: string }) {
  const source = parseCitation(citation);
  return (
    <View style={[styles.card, styles.clashCard, styles.productClash]}>
      <View style={styles.productClashTop}>
        <Pill tone="white" icon={clashIcon(kind)}>
          {interactionLabel(kind)}
        </Pill>
        {source ? <SourceChip source={source} onTint /> : null}
      </View>
      <Txt variant="headline">{`With ${otherProduct}`}</Txt>
      {ingredients.length ? (
        <Txt variant="inci" color={colors.textOnTint}>
          {ingredients.join(' + ')}
        </Txt>
      ) : null}
      {reason ? (
        <Txt variant="body" style={styles.productClashReason}>
          {reason}
        </Txt>
      ) : (
        <Muted>You marked these yourself.</Muted>
      )}
      {interpretation ? <InterpretationNote kind={kind} text={interpretation} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  disc: { width: 34, height: 34, borderRadius: 17, alignItems: 'center', justifyContent: 'center' },
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    paddingHorizontal: space.sm,
    paddingVertical: 10,
  },
  clashCard: { backgroundColor: colors.clashSoft, borderColor: colors.clashLine },
  cardHeader: { flexDirection: 'row', alignItems: 'center', gap: 10, minHeight: 34 },
  cardHeaderText: { flex: 1, gap: 2 },
  cardBody: { gap: 10, paddingTop: space.sm },
  bodyText: { fontSize: 14.5, lineHeight: 21 },
  found: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 6 },
  sources: { gap: 6 },
  sourceLine: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  sourceTitle: { flex: 1 },
  sourceChip: {
    minHeight: 28,
    paddingHorizontal: 9,
    borderRadius: radius.xs,
    borderWidth: 1,
    borderColor: colors.lineChip,
    backgroundColor: colors.bg,
    justifyContent: 'center',
    alignSelf: 'flex-start',
  },
  sourceChipOnTint: { backgroundColor: colors.surface },
  sourceChipText: { fontSize: 11.5 },
  pressed: { opacity: 0.7 },
  because: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 32, alignSelf: 'flex-start' },
  becauseText: { fontFamily: fonts.semibold },
  note: {
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: colors.lineDashed,
    borderRadius: 14,
    paddingVertical: 10,
    paddingHorizontal: space.sm,
    gap: 4,
    backgroundColor: colors.surfaceTranslucent,
  },
  productClash: { padding: space.card, gap: space.xs },
  productClashTop: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  productClashReason: { fontSize: 13.5, lineHeight: 20 },
});
