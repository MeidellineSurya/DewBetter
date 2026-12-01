import { phoneTimeZone, shiftTime, timeLabel } from '../src/lib/times';

test('times move by minutes and go round midnight', () => {
  expect(shiftTime('22:00:00', 15)).toBe('22:15:00');
  expect(shiftTime('07:30:00', -15)).toBe('07:15:00');
  expect(shiftTime('23:45:00', 30)).toBe('00:15:00');
  expect(shiftTime('00:00:00', -15)).toBe('23:45:00');
  expect(timeLabel('07:30:00')).toBe('07:30');
});

test('the phone knows its time zone by name', () => {
  expect(phoneTimeZone()).toMatch(/^[A-Za-z_]+(\/[A-Za-z_+-]+)*$/);
});
