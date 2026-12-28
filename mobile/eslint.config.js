// https://docs.expo.dev/guides/using-eslint/
const { defineConfig } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');

// DewBetter's own rules: what the decision log says, checked. Each message says what to do
// instead, because the one reading it is often an agent in the middle of a change.

const COLOUR_MESSAGE =
  "Colours come from src/theme.ts (DECISION_LOG.md D-046). Use a token from `colors` or `gradients` there, " +
  "or add a named token with this exact value. If this string isn't a colour, disable the rule on this line and say why.";
const ROUTER_MESSAGE =
  'DewBetter uses React Navigation, not Expo Router (DECISION_LOG.md D-008). ' +
  'Declare the screen in App.tsx and type its params in src/navigation/types.ts.';
const FETCH_MESSAGE =
  'The app talks to the API only through src/api/ (DECISION_LOG.md D-072). Call a function in ' +
  'src/api/endpoints.ts, adding one there that uses request() from src/api/client.ts: it handles ' +
  'the base URL, sign-in tokens, timeouts and errors.';
const ROUTER_PATTERNS = [{ group: ['expo-router', 'expo-router/*'], message: ROUTER_MESSAGE }];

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
        { selector: 'Literal[value=/^#[0-9a-fA-F]{3,8}$/]', message: COLOUR_MESSAGE },
        { selector: 'Literal[value=/^(rgb|hsl)a?\\(/]', message: COLOUR_MESSAGE },
      ],
    },
  },
  {
    files: ['**/*.{js,jsx,ts,tsx}'],
    rules: {
      'no-restricted-imports': [
        'error',
        { patterns: ROUTER_PATTERNS },
      ],
    },
  },
  {
    // One client handles every call to the API: tokens, refresh, timeouts, errors (D-017, D-072).
    files: ['src/**/*.{ts,tsx}', 'App.tsx'],
    ignores: ['src/api/**'],
    rules: {
      'no-restricted-globals': ['error', { name: 'fetch', message: FETCH_MESSAGE }],
      // A later block's options replace an earlier block's for the same rule, so the router
      // patterns are repeated here. expo/fetch is Expo's own fetch, imported rather than global.
      'no-restricted-imports': [
        'error',
        { paths: [{ name: 'expo/fetch', message: FETCH_MESSAGE }], patterns: ROUTER_PATTERNS },
      ],
    },
  },
]);
