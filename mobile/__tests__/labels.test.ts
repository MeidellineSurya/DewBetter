import {
  ageLabel,
  dateLine,
  flagCountLabel,
  frequencyLabel,
  functionLabel,
  greeting,
  positionLabel,
  shownBecauseLabel,
  lensItems,
  skinSummary,
  matchLabel,
  parseTypedIngredients,
  readingNote,
  scheduleLabel,
  titleCase,
} from '../src/lib/labels';
import { keyMatches } from '../src/lib/cacheKeys';

test('frequency labels', () => {
  expect(frequencyLabel({ kind: 'daily' })).toBe('Every day');
  expect(frequencyLabel({ kind: 'every_n_days', every_n_days: 2 })).toBe('Every other day');
  expect(frequencyLabel({ kind: 'every_n_days', every_n_days: 3 })).toBe('Every 3 days');
  expect(frequencyLabel({ kind: 'times_per_week', times_per_week: 1 })).toBe('Once a week');
  expect(frequencyLabel({ kind: 'weekdays', weekdays: [3, 0] })).toBe('Mon, Thu');
});

test('match labels say how sure the match is', () => {
  const match = { ingredient_id: 'x', inci_name: 'GLYCERIN', score: 1 };
  expect(matchLabel({ ...match, method: 'exact' })).toEqual({ text: 'GLYCERIN', tone: 'ok' });
  expect(matchLabel({ ...match, method: 'fuzzy', score: 0.9 })).toEqual({
    text: 'Read as GLYCERIN?',
    tone: 'check',
  });
  expect(matchLabel(null)).toEqual({ text: 'Not recognized', tone: 'unknown' });
});

test('a fallback reading is a warning to check the list', () => {
  expect(readingNote('splitter_fallback')).toMatchObject({ warn: true, title: 'Read without the label-reading model' });
  expect(readingNote('model')).toMatchObject({ warn: false });
  expect(readingNote('model').text).toMatch(/label-reading model, then matched to the EU’s CosIng database/);
});

test('schedules read as one phrase', () => {
  expect(scheduleLabel('pm', { kind: 'every_n_days', every_n_days: 2 })).toBe('Every other evening');
  expect(scheduleLabel('pm', { kind: 'daily' })).toBe('Every evening');
  expect(scheduleLabel('am', { kind: 'daily' })).toBe('Every morning');
  expect(scheduleLabel('either', { kind: 'daily' })).toBe('Every day');
  expect(scheduleLabel('pm', { kind: 'every_n_days', every_n_days: 3 })).toBe('Every 3 days, evening');
  expect(scheduleLabel('am', { kind: 'times_per_week', times_per_week: 3 })).toBe('3 times a week, morning');
  expect(scheduleLabel('pm', { kind: 'weekdays', weekdays: [0, 3] })).toBe('Mon, Thu, evening');
});

test('summary counts', () => {
  expect(flagCountLabel('warning', 1)).toBe('1 to avoid');
  expect(flagCountLabel('caution', 1)).toBe('1 caution');
  expect(flagCountLabel('caution', 2)).toBe('2 cautions');
  expect(flagCountLabel('info', 1)).toBe('1 good to know');
});

test('dates and greetings for Today', () => {
  const evening = new Date(2026, 10, 26, 20, 0);
  expect(dateLine(evening)).toBe('Thursday 26 November');
  expect(greeting(evening)).toBe('Good evening');
  expect(greeting(new Date(2026, 10, 26, 8, 0))).toBe('Good morning');
});

test('INCI capitals as a person writes them', () => {
  expect(titleCase('GLYCERIN')).toBe('Glycerin');
  expect(titleCase('CAPRYLIC/CAPRIC TRIGLYCERIDE')).toBe('Caprylic/Capric Triglyceride');
});

test('typed ingredients split like the API splits them', () => {
  expect(parseTypedIngredients('Aqua\nGlycerin, Niacinamide')).toEqual(['Aqua', 'Glycerin', 'Niacinamide']);
  expect(parseTypedIngredients('Water, 1,2-Hexanediol, Parfum (Linalool, Limonene)')).toEqual([
    'Water',
    '1,2-Hexanediol',
    'Parfum (Linalool, Limonene)',
  ]);
  expect(parseTypedIngredients(' , \n ')).toEqual([]);
});

test('cache keys: a trailing colon matches a whole family', () => {
  expect(keyMatches('product:', 'product:123')).toBe(true);
  expect(keyMatches('products', 'products')).toBe(true);
  expect(keyMatches('products', 'product:123')).toBe(false);
});

test('age labels', () => {
  const now = Date.UTC(2026, 10, 25, 12);
  expect(ageLabel(now - 10_000, now)).toBe('just now');
  expect(ageLabel(now - 5 * 60_000, now)).toBe('5 min ago');
  expect(ageLabel(now - 3 * 3_600_000, now)).toBe('3 h ago');
});

test('the profile lens lists skin answers, then avoided ingredients', () => {
  const profile = {
    skin_type: 'dry' as const,
    is_sensitive: true,
    concerns: ['acne' as const],
    avoided_ingredients: [{ name: 'Fragrance' }],
  };
  expect(lensItems(profile)).toEqual([
    { label: 'Dry', avoid: false },
    { label: 'Sensitive', avoid: false },
    { label: 'Acne', avoid: false },
    { label: 'Fragrance', avoid: true },
  ]);
  expect(skinSummary(profile)).toBe('Dry · Sensitive · Acne');
});

test('why a flag is shown, in words', () => {
  const none = { everyone: false, avoid_list: false, sensitive: false, skin_type: null, concerns: [] };
  expect(shownBecauseLabel({ ...none, sensitive: true, skin_type: 'dry', concerns: ['acne'] })).toBe('dry · sensitive · acne');
  expect(shownBecauseLabel({ ...none, everyone: true })).toBe('everyone');
  expect(shownBecauseLabel({ ...none, avoid_list: true })).toBe('your avoid list');
});

test('CosIng function terms keep their words, readably', () => {
  expect(functionLabel('BUFFERING')).toBe('Buffering');
  expect(functionLabel('SKIN CONDITIONING - HUMECTANT')).toBe('Skin conditioning – humectant');
});

test('where an ingredient sits on its label', () => {
  expect(positionLabel(2, 5)).toBe('2nd of 5 ingredients, near the top');
  expect(positionLabel(3, 6)).toBe('3rd of 6 ingredients, in the middle');
  expect(positionLabel(6, 6)).toBe('6th of 6 ingredients, near the end');
  expect(positionLabel(11, 19)).toBe('11th of 19 ingredients, in the middle');
});
