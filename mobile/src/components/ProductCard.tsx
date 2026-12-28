// A product on the shelf grid: a tinted tile with the product's initial (there are no
// packshots), its name, ingredient count and routines, and how many clashes it has.

import { Pressable, StyleSheet, View } from 'react-native';

import { colors, radius, space } from '../theme';
import Icon from './Icon';
import { Pill, Txt } from './ui';

// Alternating soft tints, chosen from the name so a product keeps its colour.
const TILES = [
  { bg: colors.pmSoft, fg: colors.pm },
  { bg: colors.primarySoft, fg: colors.primary },
  { bg: colors.amSoft, fg: colors.am },
  { bg: colors.clashSoft, fg: colors.avoid },
];

function tileFor(name: string) {
  let sum = 0;
  for (const char of name) sum += char.charCodeAt(0);
  return TILES[sum % TILES.length];
}

export default function ProductCard({
  name,
  subtitle,
  clashes,
  isNew = false,
  onPress,
}: {
  name: string;
  subtitle: string;
  clashes: number;
  isNew?: boolean; // just saved: a soft fern ring and a "New" badge
  onPress: () => void;
}) {
  const tile = tileFor(name);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${name}, ${subtitle}${clashes ? `, ${clashes} clash${clashes === 1 ? '' : 'es'}` : ''}${isNew ? ', new' : ''}`}
      onPress={onPress}
      testID={`product-card-${name}`}
      style={({ pressed }) => [styles.card, isNew && styles.cardNew, pressed && styles.pressed]}
    >
      <View style={[styles.tile, { backgroundColor: tile.bg }]}>
        <Txt variant="displayXL" color={tile.fg} style={styles.initial}>
          {name.trim().charAt(0).toUpperCase()}
        </Txt>
        <Icon name="drop" color={tile.fg} />
        {isNew ? (
          <View style={styles.newBadge}>
            <Txt variant="caption" color={colors.onPrimary}>
              New
            </Txt>
          </View>
        ) : null}
      </View>
      <View style={styles.body}>
        <Txt variant="headline" numberOfLines={2}>
          {name}
        </Txt>
        <Txt variant="footnote" color={colors.textMuted} numberOfLines={2}>
          {subtitle}
        </Txt>
        {clashes ? (
          <Pill tone="clash" icon="clash">
            {clashes === 1 ? '1 clash' : `${clashes} clashes`}
          </Pill>
        ) : null}
      </View>
    </Pressable>
  );
}

/** The dashed last card: scan another label. */
export function AddProductCard({ onPress }: { onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      style={({ pressed }) => [styles.card, styles.addCard, pressed && styles.pressed]}
    >
      <Icon name="scan" size={26} color={colors.primary} />
      <Txt variant="headline" color={colors.primary}>
        Scan a label
      </Txt>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    flex: 1,
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.line,
    overflow: 'hidden',
  },
  cardNew: { borderColor: colors.primary, borderWidth: 1.5, shadowColor: colors.primarySoft, shadowOpacity: 1, shadowRadius: 0, shadowOffset: { width: 0, height: 0 } },
  tile: { height: 118, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 2 },
  initial: { fontSize: 64, lineHeight: 70 },
  newBadge: {
    position: 'absolute',
    left: space.xs,
    top: space.xs,
    backgroundColor: colors.primary,
    borderRadius: radius.pill,
    paddingHorizontal: 9,
    paddingVertical: 3,
  },
  body: { padding: space.sm, gap: 5 },
  addCard: {
    minHeight: 190,
    borderStyle: 'dashed',
    borderColor: colors.lineDashed,
    borderWidth: 1.5,
    backgroundColor: 'transparent',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.xs,
  },
  pressed: { opacity: 0.7 },
});
