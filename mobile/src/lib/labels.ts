// Turning API values into words for the screen. Pure functions, unit tested in __tests__.

import type {
  CleanupMethod,
  ProfileOut,
  ShownBecauseOut,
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

export const TIMES_OF_DAY: { value: TimeOfDay; label: string; short: string }[] = [
  { value: 'am', label: 'Morning', short: 'Morning' },
  { value: 'pm', label: 'Evening', short: 'Evening' },
  { value: 'both', label: 'Morning and evening', short: 'Both' },
  { value: 'either', label: 'Either', short: 'Either' },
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

/**
 * When and how often, as one phrase: "Every other evening", "Every morning", "3 times a week,
 * evening". Used on routine rows and on Today.
 */
export function scheduleLabel(time: TimeOfDay, frequency: Frequency): string {
  const when = { am: 'morning', pm: 'evening', both: 'morning and evening', either: 'day' }[time];
  const suffix = time === 'either' ? '' : `, ${when}`;
  switch (frequency.kind) {
    case 'daily':
      return `Every ${when}`;
    case 'every_n_days':
      return frequency.every_n_days === 2
        ? `Every other ${when}`
        : `Every ${frequency.every_n_days} days${suffix}`;
    case 'times_per_week':
    case 'weekdays':
      return `${frequencyLabel(frequency)}${suffix}`;
  }
}

export const SEVERITY_ORDER: FlagSeverity[] = ['warning', 'caution', 'info'];

/** The summary strip's words for a count of flags: "1 to avoid", "2 cautions", "1 good to know". */
export function flagCountLabel(severity: FlagSeverity, count: number): string {
  switch (severity) {
    case 'warning':
      return `${count} to avoid`;
    case 'caution':
      return count === 1 ? '1 caution' : `${count} cautions`;
    case 'info':
      return `${count} good to know`;
  }
}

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

/**
 * How the ingredient list was read. A fallback reading is a warning to check the list before
 * saving; the other two are a quiet note under the list.
 */
export function readingNote(method: CleanupMethod | null): { warn: boolean; title?: string; text: string } {
  switch (method) {
    case 'model':
      return {
        warn: false,
        text: 'Read from the photo by the label-reading model, then matched to the EU’s CosIng database.',
      };
    case 'splitter_fallback':
      return {
        warn: true,
        title: 'Read without the label-reading model',
        text: 'It was unavailable, so this list may include extra text from the photo. Please check it before saving.',
      };
    default:
      return { warn: false, text: 'Matched to the EU’s CosIng database.' };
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
 * The profile "lens" every scan is read through: skin type, sensitivity, concerns, then the
 * avoided ingredients. Shown as pills on You, on Today and at the end of onboarding.
 */
export function lensItems(
  profile: Pick<ProfileOut, 'skin_type' | 'is_sensitive' | 'concerns'> & { avoided_ingredients: { name: string }[] },
): { label: string; avoid: boolean }[] {
  const items: { label: string; avoid: boolean }[] = [];
  const skinType = SKIN_TYPES.find((option) => option.value === profile.skin_type);
  if (skinType) items.push({ label: skinType.label, avoid: false });
  if (profile.is_sensitive) items.push({ label: 'Sensitive', avoid: false });
  for (const concern of SKIN_CONCERNS) {
    if (profile.concerns.includes(concern.value)) items.push({ label: concern.label, avoid: false });
  }
  for (const avoided of profile.avoided_ingredients) items.push({ label: avoided.name, avoid: true });
  return items;
}

/** "Dry · Sensitive · Acne": the skin part of the lens, for section labels. */
export function skinSummary(profile: Pick<ProfileOut, 'skin_type' | 'is_sensitive' | 'concerns'>): string {
  return lensItems({ ...profile, avoided_ingredients: [] })
    .map((item) => item.label)
    .join(' · ');
}

/**
 * Why a flag is shown, in words: "dry · sensitive · acne", "everyone", or "your avoid list".
 * The same words as the profile lens, so a "Shown because" link lands on familiar ground.
 */
export function shownBecauseLabel(because: ShownBecauseOut): string {
  if (because.avoid_list) return 'your avoid list';
  if (because.everyone) return 'everyone';
  const parts: string[] = [];
  const skinType = SKIN_TYPES.find((option) => option.value === because.skin_type);
  if (skinType) parts.push(skinType.label.toLowerCase());
  if (because.sensitive) parts.push('sensitive');
  for (const concern of SKIN_CONCERNS) {
    if (because.concerns.includes(concern.value)) parts.push(concern.label.toLowerCase());
  }
  return parts.join(' · ');
}

/**
 * A CosIng function term, readable: "SKIN CONDITIONING - HUMECTANT" → "Skin conditioning –
 * humectant". The words are CosIng's own: we don't rephrase them into claims.
 */
export function functionLabel(term: string): string {
  const lower = term.toLowerCase().replace(/ - /g, ' – ');
  return lower.charAt(0).toUpperCase() + lower.slice(1);
}

function ordinal(n: number): string {
  const tens = n % 100;
  if (tens >= 11 && tens <= 13) return `${n}th`;
  return `${n}${{ 1: 'st', 2: 'nd', 3: 'rd' }[n % 10] ?? 'th'}`;
}

/** Where an ingredient sits on its label: "2nd of 5 ingredients" and "near the top". */
export function positionParts(position: number, total: number): { rank: string; where: string } {
  // Thirds of the list. Only a rough guide: labels list larger amounts first, but below about
  // 1% the order can vary.
  let where = 'in the middle';
  if (position <= Math.ceil(total / 3)) where = 'near the top';
  else if (position > total - Math.floor(total / 3)) where = 'near the end';
  return { rank: `${ordinal(position)} of ${total} ingredients`, where };
}

/** "2nd of 5 ingredients, near the top". */
export function positionLabel(position: number, total: number): string {
  const { rank, where } = positionParts(position, total);
  return `${rank}, ${where}`;
}

const DAY_NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

/** "Thursday 26 November", for the top of Today. */
export function dateLine(date: Date): string {
  return `${DAY_NAMES[date.getDay()]} ${date.getDate()} ${MONTH_NAMES[date.getMonth()]}`;
}

/** "26 Nov", for a scan in a list. */
export function shortDate(date: Date): string {
  return `${date.getDate()} ${MONTH_NAMES[date.getMonth()].slice(0, 3)}`;
}

export function greeting(date: Date): string {
  const hour = date.getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 18) return 'Good afternoon';
  return 'Good evening';
}

/** CosIng's capitals as a person would write them: "CAPRYLIC/CAPRIC TRIGLYCERIDE" → "Caprylic/Capric Triglyceride". */
export function titleCase(inci: string): string {
  return inci.toLowerCase().replace(/(^|[\s/(-])([a-z])/g, (_, before: string, letter: string) => before + letter.toUpperCase());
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
