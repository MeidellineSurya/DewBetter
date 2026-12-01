// Times of day as the API sends them ("22:00:00"), for the usual-times steppers. Pure functions,
// unit tested.

const DAY_MINUTES = 24 * 60;

/** "22:00:00" → "22:00". */
export function timeLabel(time: string): string {
  return time.slice(0, 5);
}

/** Move a time by some minutes, going round midnight: ("23:45:00", 30) → "00:15:00". */
export function shiftTime(time: string, minutes: number): string {
  const [hours, mins] = time.split(':').map(Number);
  const total = (hours * 60 + mins + minutes + DAY_MINUTES) % DAY_MINUTES;
  const two = (n: number) => String(n).padStart(2, '0');
  return `${two(Math.floor(total / 60))}:${two(total % 60)}:00`;
}

/** The phone's time zone, e.g. "Europe/Paris". */
export function phoneTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone;
}
