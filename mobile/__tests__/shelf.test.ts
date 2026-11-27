import type { ConflictOut, ProductOut, RoutineOut } from '../src/api/types';
import { clashCounts, clashesInRoutine, filterShelf, otherProduct, routinesByProduct } from '../src/lib/shelf';

const product = (id: string, name: string) => ({ id, name }) as ProductOut;
const toner = product('t', 'AHA toner');
const serum = product('s', 'Night serum');
const cream = product('c', 'Barrier cream');

const clash: ConflictOut = {
  id: 'x',
  source: 'ingredient_rule',
  products: [
    { id: 't', name: 'AHA toner' },
    { id: 's', name: 'Night serum' },
  ],
  kind: 'avoid_same_day',
  reason: 'Retinoids can make skin more sensitive or peel…',
  interpretation: 'The AAD doesn’t give a schedule…',
  source_citation: null,
  ingredients: ['GLYCOLIC ACID', 'RETINOL'],
  note: null,
  created_at: '2026-11-26T00:00:00Z',
};

const windDown = {
  id: 'r',
  name: 'Wind down',
  is_active: true,
  rules: [
    { product_id: 's', product_name: 'Night serum', time_of_day: 'pm', frequency: { kind: 'every_n_days', every_n_days: 2 } },
    { product_id: 'c', product_name: 'Barrier cream', time_of_day: 'pm', frequency: { kind: 'daily' } },
  ],
} as RoutineOut;

test('clash counts and the other product in a mark', () => {
  const counts = clashCounts([clash]);
  expect(counts.get('t')).toBe(1);
  expect(counts.get('c')).toBeUndefined();
  expect(otherProduct(clash, 't')?.name).toBe('Night serum');
});

test('a clash counts inside a routine only when both products are in it', () => {
  expect(clashesInRoutine(windDown, [clash])).toEqual([]);
  const withToner = {
    ...windDown,
    rules: [...windDown.rules, { ...windDown.rules[0], product_id: 't', product_name: 'AHA toner' }],
  };
  expect(clashesInRoutine(withToner, [clash])).toEqual([clash]);
});

test('shelf filters', () => {
  const products = [toner, serum, cream];
  const counts = clashCounts([clash]);
  const memberships = routinesByProduct([windDown]);
  expect(filterShelf(products, 'clash', counts, memberships).map((p) => p.name)).toEqual(['AHA toner', 'Night serum']);
  expect(filterShelf(products, 'inRoutine', counts, memberships).map((p) => p.name)).toEqual(['Night serum', 'Barrier cream']);
  expect(filterShelf(products, 'notInRoutine', counts, memberships).map((p) => p.name)).toEqual(['AHA toner']);
});
