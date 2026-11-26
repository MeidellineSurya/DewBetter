import {
  ageLabel,
  cleanupNote,
  frequencyLabel,
  matchLabel,
  parseTypedIngredients,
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

test('a fallback reading is explained; a typed list needs no note', () => {
  expect(cleanupNote('splitter_fallback')).toMatch(/Basic reading/);
  expect(cleanupNote('splitter')).toBeNull();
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
