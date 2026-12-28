// The label swatch: the ingredient text set in small mono capitals on a warm card gradient.
// It stands in for a product picture, which DewBetter doesn't have (no packshots, and label
// photos aren't kept), and shows what was actually read.

import type { ReactNode } from 'react';
import { StyleSheet, Text, View, type ViewStyle } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Svg, { Defs, LinearGradient, Rect, Stop } from 'react-native-svg';

import { colors, fonts, gradients } from '../theme';

/** "INGREDIENTS: AQUA, GLYCOLIC ACID, …" from a list of names. */
export function swatchText(names: string[]): string {
  return `INGREDIENTS: ${names.join(', ').toUpperCase()}`;
}

export default function LabelSwatch({
  text,
  height,
  fontSize = 10,
  borderRadius = 0,
  paddingTop = 20,
  style,
}: {
  text: string;
  height: number;
  fontSize?: number;
  borderRadius?: number;
  paddingTop?: number;
  style?: ViewStyle;
}) {
  // Decorative, so hidden from screen readers. Buttons drawn over it are siblings, not
  // children, or they'd be hidden too.
  return (
    <View
      style={[styles.swatch, { height, borderRadius }, style]}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <Svg style={StyleSheet.absoluteFill} preserveAspectRatio="none" viewBox="0 0 100 100">
        <Defs>
          <LinearGradient id="label" x1="0" y1="0" x2="0.2" y2="1">
            {gradients.labelSwatch.map((stop) => (
              <Stop key={stop.offset} offset={stop.offset} stopColor={stop.color} />
            ))}
          </LinearGradient>
        </Defs>
        <Rect x="0" y="0" width="100" height="100" fill="url(#label)" />
      </Svg>
      <Text
        style={[styles.text, { fontSize, lineHeight: fontSize * 1.55, paddingTop }]}
        numberOfLines={Math.max(1, Math.floor((height - paddingTop - 8) / (fontSize * 1.55)))}
        allowFontScaling={false}
      >
        {text.toUpperCase()}
      </Text>
    </View>
  );
}

/**
 * A full-bleed swatch at the top of a screen, under the status bar, with buttons over it
 * (back or close on the left, an action on the right).
 */
export function SwatchHeader({
  text,
  height = 150,
  left,
  right,
}: {
  text: string;
  height?: number;
  left?: ReactNode;
  right?: ReactNode;
}) {
  const insets = useSafeAreaInsets();
  return (
    <View>
      <LabelSwatch text={text} height={height + insets.top} paddingTop={insets.top + 60} />
      <View style={[styles.headerButtons, { top: insets.top + 4 }]}>
        {left}
        <View style={styles.headerRight}>{right}</View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  headerButtons: { position: 'absolute', left: 16, right: 16, flexDirection: 'row' },
  headerRight: { marginLeft: 'auto' },
  swatch: { overflow: 'hidden', paddingHorizontal: 20 },
  text: { fontFamily: fonts.mono, color: colors.labelInk, letterSpacing: 0.3 },
});
