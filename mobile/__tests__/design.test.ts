import type { EntryOut, FlagOut, InteractionOut } from '../src/api/types';
import { clashingProducts, countBySeverity, flagsFor, namesToSave, readingStats } from '../src/lib/results';
import { parseCitation, shortTitle, sourceChipLabel } from '../src/lib/sources';
import { candidatePatterns, possibleWeek } from '../src/lib/week';

const match = (inci: string, method: 'exact' | 'alias' | 'fuzzy' = 'exact') => ({
  ingredient_id: inci,
  inci_name: inci,
  method,
  score: 1,
});

// The sample scan from the design brief: a misspelling and a junk line.
const entries: EntryOut[] = [
  { position: 0, name: 'Aqua', match: match('AQUA') },
  { position: 1, name: 'Glycolic Acid', match: match('GLYCOLIC ACID') },
  { position: 2, name: 'Glycerln', match: match('GLYCERIN', 'fuzzy') },
  { position: 3, name: 'Parfum', match: match('PARFUM') },
  { position: 4, name: 'Linalool', match: match('LINALOOL') },
  { position: 5, name: 'Made in France', match: null },
];

test('reading stats count recognised, guesses to confirm and unrecognised entries', () => {
  expect(readingStats(entries, { confirmed: [], changed: {} })).toEqual({
    total: 6,
    recognised: 4,
    toConfirm: 1,
    notRecognised: 1,
  });
  // Saying yes to "Read as GLYCERIN?" makes it recognised.
  expect(readingStats(entries, { confirmed: [2], changed: {} })).toMatchObject({ recognised: 5, toConfirm: 0 });
});

test('saving uses the confirmed name, the corrected name, and leaves out removed lines', () => {
  expect(namesToSave(entries, { confirmed: [2], changed: {} }, [5])).toEqual([
    'Aqua',
    'Glycolic Acid',
    'Glycerin',
    'Parfum',
    'Linalool',
  ]);
  expect(namesToSave(entries, { confirmed: [], changed: { 2: 'Glycerine' } })[2]).toBe('Glycerine');
});

test('flags are linked to the ingredients that triggered them', () => {
  const shown_because = { everyone: true, avoid_list: false, sensitive: false, skin_type: null, concerns: [] };
  const flags: FlagOut[] = [
    { code: 'a', severity: 'caution', title: 'T', message: 'M', ingredients: ['Parfum', 'Linalool'], sources: [], shown_because },
    { code: 'b', severity: 'info', title: 'T', message: 'M', ingredients: ['Glycolic Acid'], sources: [], shown_because },
  ];
  expect(flagsFor('Linalool', flags).map((flag) => flag.code)).toEqual(['a']);
  expect(countBySeverity(flags)).toEqual({ warning: 0, caution: 1, info: 1 });
});

test('clashing products are named once each', () => {
  const night = { id: '1', name: 'Night serum' };
  const clash = { kind: 'avoid_same_day', reason: '', interpretation: null, source: '', ingredients: [] } as const;
  const interactions: InteractionOut[] = [
    { ...clash, ingredients: [], other_product: night },
    { ...clash, ingredients: [], other_product: night },
    { ...clash, ingredients: [], other_product: null },
  ];
  expect(clashingProducts(interactions)).toEqual(['Night serum']);
});

test('source chips are named after the site', () => {
  expect(sourceChipLabel('https://www.aad.org/public/everyday-care')).toBe('AAD');
  expect(sourceChipLabel('https://www.fda.gov/cosmetics/x')).toBe('FDA');
  expect(sourceChipLabel('https://eur-lex.europa.eu/eli/reg/2023/1545/oj')).toBe('EU');
  expect(sourceChipLabel('https://doi.org/10.1046/j.1365-2133.1998.1390s2008.x')).toBe('Study');
  expect(sourceChipLabel('https://pubchem.ncbi.nlm.nih.gov/compound/444795')).toBe('PubChem');
  expect(sourceChipLabel('https://ec.europa.eu/growth/tools-databases/cosing/')).toBe('CosIng');
  expect(sourceChipLabel('https://example.org/page')).toBe('example.org');
});

test('a citation splits into its title and link', () => {
  const citation =
    'American Academy of Dermatology, "How to safely exfoliate at home" (updated 2026-02-06). https://www.aad.org/public/everyday-care/skin-care-secrets/routine/safely-exfoliate-at-home';
  const source = parseCitation(citation)!;
  expect(source.url).toBe('https://www.aad.org/public/everyday-care/skin-care-secrets/routine/safely-exfoliate-at-home');
  expect(shortTitle(source.title)).toBe('How to safely exfoliate at home');
  expect(parseCitation('No link here')).toBeNull();
});

test('every other day can start on either of the first two days', () => {
  const patterns = candidatePatterns({ kind: 'every_n_days', every_n_days: 2 });
  expect(patterns).toHaveLength(2);
  expect(patterns[0]).toEqual([true, false, true, false, true, false, true]);
  expect(patterns[1]).toEqual([false, true, false, true, false, true, false]);
});

test('two every-other-evening products that clash can alternate', () => {
  const week = possibleWeek(
    [
      { key: 'serum', time: 'pm', frequency: { kind: 'every_n_days', every_n_days: 2 } },
      { key: 'toner', time: 'pm', frequency: { kind: 'every_n_days', every_n_days: 2 } },
    ],
    [{ a: 'serum', b: 'toner', kind: 'avoid_same_day' }],
  );
  expect(week.fits).toBe(true);
  expect(week.days.serum.some((on, day) => on && week.days.toner[day])).toBe(false);
});

test('an every-day product cannot be kept apart from anything', () => {
  const week = possibleWeek(
    [
      { key: 'serum', time: 'pm', frequency: { kind: 'daily' } },
      { key: 'toner', time: 'pm', frequency: { kind: 'every_n_days', every_n_days: 2 } },
    ],
    [{ a: 'serum', b: 'toner', kind: 'avoid_same_day' }],
  );
  expect(week.fits).toBe(false);
});

test('"not at the same time of day" fits when one is mornings and the other evenings', () => {
  const week = possibleWeek(
    [
      { key: 'gel', time: 'am', frequency: { kind: 'daily' } },
      { key: 'cream', time: 'pm', frequency: { kind: 'daily' } },
    ],
    [{ a: 'gel', b: 'cream', kind: 'avoid_same_session' }],
  );
  expect(week.fits).toBe(true);
});
