import type { PlanStepOut } from '../src/api/types';
import { choiceButton, dayAfter, dayParts, planRange, shortDay, stepArguments, stepOutcome, stepWhy } from '../src/lib/plans';

function step(changes: Partial<PlanStepOut>): PlanStepOut {
  return {
    position: 1,
    kind: 'tool',
    text: null,
    tool: 'schedule',
    arguments: null,
    result: null,
    duration_ms: null,
    prompt_tokens: null,
    output_tokens: null,
    created_at: '2026-12-03T10:00:00Z',
    ...changes,
  };
}

describe('dates', () => {
  test('a plan within one month names the month once', () => {
    expect(planRange('2026-12-07', '2026-12-13')).toBe('7 – 13 Dec');
  });

  test('a plan across two months names both', () => {
    expect(planRange('2026-11-30', '2026-12-06')).toBe('30 Nov – 6 Dec');
  });

  test('a day reads as its weekday and date', () => {
    expect(dayParts('2026-12-10')).toEqual({ weekday: 'Thu', date: 10 });
    expect(shortDay('2026-12-13')).toBe('13 Dec');
  });

  test('the next plan starts the day after, across months and years', () => {
    expect(dayAfter('2026-11-30')).toBe('2026-12-01');
    expect(dayAfter('2026-12-31')).toBe('2027-01-01');
  });
});

describe('choices', () => {
  test('a time choice confirms with its time', () => {
    expect(choiceButton({ label: 'Later, at 23:45', detail: null, kind: 'time' })).toBe('Use 23:45');
  });

  test('picking a time confirms with the picked time', () => {
    const pick = { label: 'I’ll pick a time', detail: null, kind: 'pick_time' as const };
    expect(choiceButton(pick)).toBe('Pick a time');
    expect(choiceButton(pick, '21:30')).toBe('Use 21:30');
  });

  test('other choices confirm with their own words', () => {
    const skip = { label: 'Skip Thursday evening this week', detail: null, kind: 'skip' as const };
    expect(choiceButton(skip)).toBe('Skip Thursday evening this week');
  });
});

describe('the trace', () => {
  test('the model’s reason is shown apart from the arguments', () => {
    const call = step({ arguments: { rule: 'r2', slots: ['2026-12-07 pm'], why: ' Fewest turns first ' } });
    expect(stepWhy(call)).toBe('Fewest turns first');
    expect(stepArguments(call)).toBe('{"rule":"r2","slots":["2026-12-07 pm"]}');
    expect(stepArguments(step({ arguments: { why: 'Start' } }))).toBe('');
  });

  test('outcomes are said in a few words', () => {
    expect(stepOutcome(step({ result: { ok: false, error: 'Not scheduled: too close' } }))).toBe(
      'Refused: Not scheduled: too close',
    );
    expect(stepOutcome(step({ result: { ok: true, now_in: ['a', 'b'] } }))).toBe('Now in 2 slots');
    expect(stepOutcome(step({ result: { ok: true, asked: 'Thursday evening is full.' } }))).toBe(
      'Asked: Thursday evening is full.',
    );
    expect(stepOutcome(step({ result: { ok: true, problems: 'none' } }))).toBe('No problems left');
    expect(stepOutcome(step({ result: { ok: true, options: [] } }))).toBe('No option gives every turn');
  });
});
