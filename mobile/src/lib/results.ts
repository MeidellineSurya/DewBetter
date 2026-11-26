// Working out what a list of read ingredients says: how sure the reading is, and which flags
// each ingredient is part of. Pure functions, unit tested.

import type { EntryOut, FlagOut, FlagSeverity, InteractionOut } from '../api/types';
import { titleCase } from './labels';

/**
 * How sure the app is about one entry:
 *   ok         recognised (an exact name or a known other name)
 *   guess      chosen by spelling similarity: "Read as GLYCERIN?"
 *   confirmed  a guess the person said yes to
 *   changed    a guess the person corrected by hand; matched again when the product is saved
 *   none       not in the ingredient database, or other text from the label
 */
export type EntryState = 'ok' | 'guess' | 'confirmed' | 'changed' | 'none';

/** What the person has decided about the guesses, by entry position. */
export type Decisions = { confirmed: number[]; changed: Record<number, string> };

export const NO_DECISIONS: Decisions = { confirmed: [], changed: {} };

export function entryState(entry: EntryOut, decisions: Decisions): EntryState {
  if (entry.position in decisions.changed) return 'changed';
  if (!entry.match) return 'none';
  if (entry.match.method !== 'fuzzy') return 'ok';
  return decisions.confirmed.includes(entry.position) ? 'confirmed' : 'guess';
}

/** "4 of 6 recognised · 1 to confirm · 1 not recognised". */
export function readingStats(entries: EntryOut[], decisions: Decisions) {
  const states = entries.map((entry) => entryState(entry, decisions));
  return {
    total: entries.length,
    recognised: states.filter((state) => state === 'ok' || state === 'confirmed').length,
    toConfirm: states.filter((state) => state === 'guess').length,
    notRecognised: states.filter((state) => state === 'none').length,
  };
}

/**
 * The names to save as a product: a confirmed guess becomes its standard name, written the way
 * a person would ("Glycerin"), and a changed entry becomes what the person typed.
 */
export function namesToSave(entries: EntryOut[], decisions: Decisions, removed: number[] = []): string[] {
  return entries
    .filter((entry) => !removed.includes(entry.position))
    .map((entry) => {
      const state = entryState(entry, decisions);
      if (state === 'changed') return decisions.changed[entry.position];
      if (state === 'confirmed' && entry.match) return titleCase(entry.match.inci_name);
      return entry.name;
    });
}

/** The flags an ingredient triggered, matched on the name as written on the label. */
export function flagsFor(name: string, flags: FlagOut[]): FlagOut[] {
  return flags.filter((flag) => flag.ingredients.includes(name));
}

export function countBySeverity(flags: FlagOut[]): Record<FlagSeverity, number> {
  const counts: Record<FlagSeverity, number> = { warning: 0, caution: 0, info: 0 };
  for (const flag of flags) counts[flag.severity] += 1;
  return counts;
}

/** The saved products this list clashes with, each named once, in the order found. */
export function clashingProducts(interactions: InteractionOut[]): string[] {
  const names: string[] = [];
  for (const interaction of interactions) {
    const name = interaction.other_product?.name;
    if (name && !names.includes(name)) names.push(name);
  }
  return names;
}
