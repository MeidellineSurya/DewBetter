// "A possible week": one way the products in a routine could fall across Monday to Sunday,
// keeping never-together pairs on different days. It only shows that a schedule can work; it
// doesn't pick the days. Picking real days is the planner's job (Phase 10).
// Pure functions, unit tested.

import type { Frequency, InteractionKind, TimeOfDay } from '../api/types';

export type WeekItem = { key: string; time: TimeOfDay; frequency: Frequency };
export type ApartRule = { a: string; b: string; kind: InteractionKind };
export type Week = { days: Record<string, boolean[]>; fits: boolean };

const DAYS = 7; // index 0 is Monday, as in the API

/** Every way one frequency can fall in a week, without repeats. */
export function candidatePatterns(frequency: Frequency): boolean[][] {
  const patterns: boolean[][] = [];
  const add = (days: number[]) => {
    const pattern = Array.from({ length: DAYS }, (_, day) => days.includes(day));
    if (!patterns.some((p) => p.every((on, day) => on === pattern[day]))) patterns.push(pattern);
  };
  const all = Array.from({ length: DAYS }, (_, day) => day);

  switch (frequency.kind) {
    case 'daily':
      add(all);
      break;
    case 'every_n_days': {
      // Every n days from some first day in the week.
      const n = frequency.every_n_days;
      for (let first = 0; first < Math.min(n, DAYS); first++) {
        add(all.filter((day) => day >= first && (day - first) % n === 0));
      }
      break;
    }
    case 'times_per_week': {
      // Spread as evenly as possible, starting on any day.
      const k = frequency.times_per_week;
      const spread = Array.from({ length: k }, (_, i) => Math.round((i * DAYS) / k));
      for (let shift = 0; shift < DAYS; shift++) add(spread.map((day) => (day + shift) % DAYS));
      break;
    }
    case 'weekdays':
      add(frequency.weekdays);
      break;
  }
  return patterns;
}

/** Whether two products' times of day can ever meet in one session. */
function sameSessionPossible(a: TimeOfDay, b: TimeOfDay): boolean {
  return !((a === 'am' && b === 'pm') || (a === 'pm' && b === 'am'));
}

function clashesBetween(
  rule: ApartRule,
  items: Map<string, WeekItem>,
  chosen: Map<string, boolean[]>,
): number {
  const a = chosen.get(rule.a);
  const b = chosen.get(rule.b);
  if (!a || !b) return 0;
  if (rule.kind === 'use_with_caution') return 0;
  if (rule.kind === 'avoid_same_session') {
    const timeA = items.get(rule.a)!.time;
    const timeB = items.get(rule.b)!.time;
    if (!sameSessionPossible(timeA, timeB)) return 0;
  }
  return a.filter((on, day) => on && b[day]).length;
}

/**
 * The week with the fewest clashing days, trying every combination of each product's possible
 * patterns. `fits` is true when no never-together pair shares a day (or, for "not at the same
 * time of day", a session).
 */
export function possibleWeek(list: WeekItem[], rules: ApartRule[]): Week {
  const items = new Map(list.map((item) => [item.key, item]));
  const relevant = rules.filter((rule) => items.has(rule.a) && items.has(rule.b));
  // Only products in a never-together pair need to move; the rest keep their first pattern.
  // That keeps the search small however many products a routine has.
  const involved = new Set(relevant.flatMap((rule) => [rule.a, rule.b]));
  const options = list.map((item) => {
    const patterns = candidatePatterns(item.frequency);
    return involved.has(item.key) ? patterns : patterns.slice(0, 1);
  });

  let best: Map<string, boolean[]> | null = null;
  let bestClashes = Infinity;
  const chosen = new Map<string, boolean[]>();

  // Depth-first over products; small routines make this a few thousand checks at most.
  function search(index: number) {
    if (bestClashes === 0) return;
    if (index === list.length) {
      const clashes = relevant.reduce((sum, rule) => sum + clashesBetween(rule, items, chosen), 0);
      if (clashes < bestClashes) {
        bestClashes = clashes;
        best = new Map(chosen);
      }
      return;
    }
    for (const pattern of options[index]) {
      chosen.set(list[index].key, pattern);
      search(index + 1);
    }
    chosen.delete(list[index].key);
  }
  search(0);

  const days: Record<string, boolean[]> = {};
  for (const [key, pattern] of best ?? new Map<string, boolean[]>()) days[key] = pattern;
  return { days, fits: bestClashes === 0 };
}
