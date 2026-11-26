// Putting the shelf, routines and never-together marks together. Pure functions, unit tested.

import type { ConflictOut, ProductOut, RoutineOut, ScheduleRuleOut } from '../api/types';

/** How many never-together marks each product has. */
export function clashCounts(conflicts: ConflictOut[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const conflict of conflicts) {
    for (const product of conflict.products) counts.set(product.id, (counts.get(product.id) ?? 0) + 1);
  }
  return counts;
}

export type Membership = { routine: RoutineOut; rule: ScheduleRuleOut };

/** The routines each product is in, with its rule in each. */
export function routinesByProduct(routines: RoutineOut[]): Map<string, Membership[]> {
  const byProduct = new Map<string, Membership[]>();
  for (const routine of routines) {
    for (const rule of routine.rules) {
      byProduct.set(rule.product_id, [...(byProduct.get(rule.product_id) ?? []), { routine, rule }]);
    }
  }
  return byProduct;
}

/** Never-together marks whose two products are both in this routine. */
export function clashesInRoutine(routine: RoutineOut, conflicts: ConflictOut[]): ConflictOut[] {
  const inRoutine = new Set(routine.rules.map((rule) => rule.product_id));
  return conflicts.filter(
    (conflict) => conflict.products.length === 2 && conflict.products.every((product) => inRoutine.has(product.id)),
  );
}

/** The other product in a mark, seen from one product. */
export function otherProduct(conflict: ConflictOut, productId: string) {
  return conflict.products.find((product) => product.id !== productId) ?? null;
}

export type ShelfFilter = 'all' | 'clash' | 'inRoutine' | 'notInRoutine';

export function filterShelf(
  products: ProductOut[],
  filter: ShelfFilter,
  clashes: Map<string, number>,
  memberships: Map<string, Membership[]>,
): ProductOut[] {
  switch (filter) {
    case 'all':
      return products;
    case 'clash':
      return products.filter((product) => (clashes.get(product.id) ?? 0) > 0);
    case 'inRoutine':
      return products.filter((product) => memberships.has(product.id));
    case 'notInRoutine':
      return products.filter((product) => !memberships.has(product.id));
  }
}
