// https://docs.expo.dev/guides/using-eslint/
const { defineConfig } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');

// DewBetter's own rules: what the decision log says, checked. Each message says what to do
// instead, because the one reading it is often an agent in the middle of a change.

const COLOUR_MESSAGE =
  "Colours come from src/theme.ts (DECISION_LOG.md D-046). Use a token from `colors` or `gradients` there, " +
  "or add a named token with this exact value. If this string isn't a colour, disable the rule on this line and say why.";

module.exports = defineConfig([
  expoConfig,
  {
    ignores: ['dist/*'],
  },
  {
    // A colour written anywhere but the theme drifts from the design (D-046).
    files: ['src/**/*.{ts,tsx}', 'App.tsx'],
    ignores: ['src/theme.ts'],
    rules: {
      'no-restricted-syntax': [
        'error',
        // No {m,n} quantifier: ESLint splits a selector on its commas.
        { selector: 'Literal[value=/^#[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]+$/]', message: COLOUR_MESSAGE },
        { selector: 'Literal[value=/^(rgb|hsl)a?\\(/]', message: COLOUR_MESSAGE },
      ],
    },
  },
]);
