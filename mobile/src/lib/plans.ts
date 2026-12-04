// Words for the week's plan: dates, counts, buttons, and the trace's steps. Pure functions,
// unit tested (__tests__/plans.test.ts).

import type { PlanChoiceOut, PlanOut, PlanQuestionOut, PlanStepOut } from '../api/types';
import { WEEKDAYS } from './labels';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "2026-12-10" as a date at noon, so no time zone can move it to another day. */
export function parseDay(day: string): Date {
  const [year, month, date] = day.split('-').map(Number);
  return new Date(year, month - 1, date, 12);
}

/** "2026-12-10" → { weekday: "Thu", date: 10 }. */
export function dayParts(day: string): { weekday: string; date: number } {
  const parsed = parseDay(day);
  return { weekday: WEEKDAYS[(parsed.getDay() + 6) % 7], date: parsed.getDate() };
}

/** "30 Nov – 6 Dec", or "7 – 13 Dec" within one month. */
export function planRange(first: string, last: string): string {
  const a = parseDay(first);
  const b = parseDay(last);
  if (a.getMonth() === b.getMonth()) return `${a.getDate()} – ${b.getDate()} ${MONTHS[b.getMonth()]}`;
  return `${a.getDate()} ${MONTHS[a.getMonth()]} – ${b.getDate()} ${MONTHS[b.getMonth()]}`;
}

/** A local date as "2026-12-10". */
export function isoDay(date: Date): string {
  const two = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

/** The day after the plan's last, for planning the next 7 days. */
export function dayAfter(day: string): string {
  const next = parseDay(day);
  next.setDate(next.getDate() + 1);
  return isoDay(next);
}

/** "2026-12-13" → "13 Dec". */
export function shortDay(day: string): string {
  const parsed = parseDay(day);
  return `${parsed.getDate()} ${MONTHS[parsed.getMonth()]}`;
}

export function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** The first question still waiting for an answer. */
export function nextQuestion(plan: PlanOut): PlanQuestionOut | undefined {
  return plan.questions.find((question) => question.answer === null);
}

/** The words on the button that confirms a choice: "Use 23:45", "Skip Thursday evening this week". */
export function choiceButton(choice: PlanChoiceOut, picked?: string): string {
  if (choice.kind === 'pick_time') return picked ? `Use ${picked}` : 'Pick a time';
  const time = choice.kind === 'time' ? /\d{2}:\d{2}/.exec(choice.label) : null;
  return time ? `Use ${time[0]}` : choice.label;
}

// --- the trace ---------------------------------------------------------------------------------

/** A tool call's arguments as compact JSON, without the model's "why" (shown on its own). */
export function stepArguments(step: PlanStepOut): string {
  const { why: _why, ...rest } = step.arguments ?? {};
  const text = JSON.stringify(rest);
  return text === '{}' ? '' : text;
}

export function stepWhy(step: PlanStepOut): string | null {
  const why = step.arguments?.why;
  return typeof why === 'string' && why.trim() ? why.trim() : null;
}

/** What came back from a tool call, in a few words. */
export function stepOutcome(step: PlanStepOut): string {
  const result = step.result ?? {};
  if (result.ok === false) return `Refused: ${String(result.error ?? 'no reason given')}`;
  if (typeof result.asked === 'string') return `Asked: ${result.asked}`;
  if (Array.isArray(result.now_in)) return `Now in ${count(result.now_in.length, 'slot', 'slots')}`;
  if (Array.isArray(result.options)) {
    return result.options.length
      ? `${count(result.options.length, 'option', 'options')} found`
      : 'No option gives every turn';
  }
  if (Array.isArray(result.problems)) return count(result.problems.length, 'problem left', 'problems left');
  if (result.problems === 'none') return 'No problems left';
  if (typeof result.time === 'string') return `Moved to ${result.time}`;
  if (typeof result.sessions === 'number') return `Finished: ${count(result.sessions, 'session', 'sessions')}`;
  if (Array.isArray(result.products)) return `${count(result.products.length, 'product', 'products')} to plan`;
  if (typeof result.calendar === 'string') return `Calendar ${result.calendar}`;
  return 'Done';
}

/** The hint the tools gave about what to do next, if any. */
export function stepNext(step: PlanStepOut): string | null {
  const next = step.result?.next;
  return Array.isArray(next) && typeof next[0] === 'string' ? next[0] : null;
}
