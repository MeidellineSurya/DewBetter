// Turning API values into words for the screen. Pure functions, unit tested in __tests__.

import type {
  CleanupMethod,
  FlagSeverity,
  Frequency,
  InteractionKind,
  MatchOut,
  SkinConcern,
  SkinType,
  TimeOfDay,
} from '../api/types';

export const SKIN_TYPES: { value: SkinType; label: string }[] = [
  { value: 'normal', label: 'Normal' },
  { value: 'dry', label: 'Dry' },
  { value: 'oily', label: 'Oily' },
  { value: 'combination', label: 'Combination' },
];

export const SKIN_CONCERNS: { value: SkinConcern; label: string }[] = [
  { value: 'acne', label: 'Acne' },
  { value: 'aging', label: 'Aging' },
  { value: 'hyperpigmentation', label: 'Dark spots' },
  { value: 'redness', label: 'Redness' },
];

export const TIMES_OF_DAY: { value: TimeOfDay; label: string }[] = [
  { value: 'am', label: 'Morning' },
  { value: 'pm', label: 'Evening' },
  { value: 'both', label: 'Morning and evening' },
  { value: 'either', label: 'Either' },
];

export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']; // 0 = Monday

export function timeOfDayLabel(time: TimeOfDay): string {
  return TIMES_OF_DAY.find((t) => t.value === time)?.label ?? time;
}

export function frequencyLabel(frequency: Frequency): string {
  switch (frequency.kind) {
    case 'daily':
      return 'Every day';
    case 'every_n_days':
      return frequency.every_n_days === 2 ? 'Every other day' : `Every ${frequency.every_n_days} days`;
    case 'times_per_week':
      return frequency.times_per_week === 1 ? 'Once a week' : `${frequency.times_per_week} times a week`;
    case 'weekdays':
      return [...frequency.weekdays]
        .sort((a, b) => a - b)
        .map((day) => WEEKDAYS[day])
        .join(', ');
  }
}

export const SEVERITY_ORDER: FlagSeverity[] = ['warning', 'caution', 'info'];

export function severityLabel(severity: FlagSeverity): string {
  return { warning: 'Avoid', caution: 'Caution', info: 'Good to know' }[severity];
}

export function interactionLabel(kind: InteractionKind): string {
  return {
    avoid_same_day: 'Not on the same day',
    avoid_same_session: 'Not at the same time of day',
    use_with_caution: 'Use with caution',
  }[kind];
}

export type MatchTone = 'ok' | 'check' | 'unknown';

/** How sure the match is, in words, for one ingredient entry. */
export function matchLabel(match: MatchOut | null): { text: string; tone: MatchTone } {
  if (match === null) return { text: 'Not recognized', tone: 'unknown' };
  if (match.method === 'fuzzy') return { text: `Read as ${match.inci_name}?`, tone: 'check' };
  return { text: match.inci_name, tone: 'ok' };
}

/** A note on how the ingredient list was read from the photo; null when there's nothing to say. */
export function cleanupNote(method: CleanupMethod | null): string | null {
  switch (method) {
    case 'model':
      return 'Read from the photo by the label-reading model.';
    case 'splitter_fallback':
      return 'Basic reading: the label-reading model was unavailable, so the list may include extra text. Check it before saving.';
    default:
      return null;
  }
}

/** "just now", "5 min ago", "3 h ago", or a date: how long ago a scan or a cache save was. */
export function ageLabel(savedAt: number, now: number = Date.now()): string {
  const minutes = Math.floor((now - savedAt) / 60_000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return new Date(savedAt).toLocaleDateString();
}

/**
 * The entries a person typed or pasted: one per line, or separated by commas. The same rule as
 * the API's splitter: a comma inside brackets, or between two digits ("1,2-Hexanediol"), is
 * part of the name.
 */
export function parseTypedIngredients(text: string): string[] {
  const entries: string[] = [];
  let current = '';
  let depth = 0;
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (char === '(' || char === '[') depth += 1;
    if (char === ')' || char === ']') depth = Math.max(depth - 1, 0);
    const betweenDigits = /\d/.test(text[i - 1] ?? '') && /\d/.test(text[i + 1] ?? '');
    const separates = char === '\n' || (char === ',' && depth === 0 && !betweenDigits);
    if (separates) {
      entries.push(current);
      current = '';
    } else {
      current += char;
    }
  }
  entries.push(current);
  return entries.map((entry) => entry.trim()).filter(Boolean);
}
