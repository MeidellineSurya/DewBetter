// Design tokens: colours, type, spacing, corner radii, elevation and motion, in one place so
// every screen looks the same. Values come from the design canvas's "Tokens & components"
// board (DECISION_LOG.md D-046). Every text and background pair there was checked against
// WCAG AA. Dark-mode values exist on the board but are planned for later.

import type { TextStyle, ViewStyle } from 'react-native';

export const colors = {
  // Ground, text and surfaces
  bg: '#FBF8F3', // milky ivory: the screen ground
  text: '#1F2A26', // ink
  textMuted: '#55605B', // secondary text and captions (6.2:1 on bg)
  textSubtle: '#6B746F', // inactive tabs only (4.6:1, the minimum)
  textOnTint: '#3E4944', // body text on tinted cards
  surface: '#FFFFFF', // cards
  line: '#E9E2D7', // card and divider lines
  lineStrong: '#DCD4C8', // input, chip and secondary-button borders
  sand: '#F1ECE4', // quiet fills
  index: '#8A8378', // ingredient position numbers

  // Brand
  primary: '#2E5E52', // fern: buttons, links, the active tab
  onPrimary: '#FFFFFF',
  primarySoft: '#DDEAE4', // selected chips, the "what we checked" ledger
  onPrimaryMuted: '#CFE0D8', // secondary text on fern
  fernText: '#DCE8E3', // body text on the fern welcome screen

  // Flag levels. Each pairs a strong colour with a soft background, and always comes with an
  // icon and a word, so colour is never the only signal.
  avoid: '#8C2F55', // Avoid; also the danger button
  avoidSoft: '#F8E3EB',
  avoidLine: '#EBC9D6',
  caution: '#7A4A00',
  cautionSoft: '#FBEBCF',
  cautionLine: '#F1DDB8',
  cautionText: '#5E3A00', // body text on cautionSoft
  know: '#2B5878', // Good to know
  knowSoft: '#E1EDF5',

  // Never-together clashes: ink on blush, linked with a dashed berry line
  clash: '#1F2A26',
  clashSoft: '#F4DFD8',
  clashLine: '#EBCFC6',

  // How sure the app is about each ingredient it read
  guess: '#5A4790', // "Read as X?": always dashed and with a "?"
  guessSoft: '#F3F0FB',
  guessLine: '#8C7BC0',

  // Time of day
  am: '#7F4510',
  amSoft: '#F7E3CC',
  pm: '#4A3F78',
  pmSoft: '#E6E0F4',
  pmLight: '#C9BDF0', // the second product in a week strip

  // Overlays
  scrim: 'rgba(31,42,38,0.32)',
  toast: '#1F2A26',
  toastMuted: '#C9D3CE',
  toastAction: '#B9E0D2',
};

export const fonts = {
  display: 'InstrumentSerif_400Regular', // headings at 24pt and up only: it's thin
  displayItalic: 'InstrumentSerif_400Regular_Italic',
  regular: 'Figtree_400Regular',
  medium: 'Figtree_500Medium',
  semibold: 'Figtree_600SemiBold',
  bold: 'Figtree_700Bold',
  mono: 'DMMono_500Medium', // INCI names and small labels
};

type TypeToken = { style: TextStyle; maxScale?: number };

/** The type scale, with the most each style may grow under iOS Dynamic Type. */
export const type = {
  displayXL: { style: { fontFamily: fonts.display, fontSize: 40, lineHeight: 44 }, maxScale: 1.4 },
  display: { style: { fontFamily: fonts.display, fontSize: 32, lineHeight: 36 }, maxScale: 1.5 },
  title: { style: { fontFamily: fonts.display, fontSize: 24, lineHeight: 28 }, maxScale: 1.5 },
  headline: { style: { fontFamily: fonts.bold, fontSize: 16, lineHeight: 21 } },
  body: { style: { fontFamily: fonts.regular, fontSize: 15.5, lineHeight: 22 } },
  callout: { style: { fontFamily: fonts.semibold, fontSize: 15, lineHeight: 20 } },
  footnote: { style: { fontFamily: fonts.medium, fontSize: 13, lineHeight: 18 } },
  caption: { style: { fontFamily: fonts.semibold, fontSize: 11.5, lineHeight: 14 }, maxScale: 1.3 },
  label: {
    // The small uppercase mono labels above sections ("FOR YOUR SKIN")
    style: { fontFamily: fonts.mono, fontSize: 11, lineHeight: 14, letterSpacing: 0.8, textTransform: 'uppercase' },
    maxScale: 1.3,
  },
  inci: { style: { fontFamily: fonts.mono, fontSize: 12, lineHeight: 16 } },
} satisfies Record<string, TypeToken>;

export type TypeVariant = keyof typeof type;

export const space = {
  xxs: 4,
  xs: 8,
  sm: 12,
  md: 16,
  lg: 20,
  xl: 24,
  xxl: 32,
  xxxl: 40,
  huge: 56,
  gutter: 20, // screen side padding
  card: 16, // card padding
};

export const radius = {
  xs: 8, // source chips
  sm: 12, // ingredient rows
  md: 16, // inputs, thumbnails
  lg: 22, // cards
  xl: 28, // sheets
  pill: 999, // buttons, pills, chips
};

// CSS-style shadows from the board, approximated with React Native's shadow props.
export const shadow = {
  raised: {
    shadowColor: colors.text,
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.18,
    shadowRadius: 12,
    elevation: 4,
  },
  scan: {
    shadowColor: colors.primary,
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.45,
    shadowRadius: 10,
    elevation: 6,
  },
} satisfies Record<string, ViewStyle>;

export const touch = { min: 44 }; // every control, chips included

export const motion = {
  fast: 160, // press, toggles
  standard: 240, // expanding a flag
  loop: 2400, // the dew reader
  reduced: 120, // the crossfade that replaces everything above under Reduce Motion
};
