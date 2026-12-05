import { exportFileName } from '../src/lib/account';

test('the export is named after the day it was made', () => {
  expect(exportFileName(new Date(2026, 11, 6, 9, 30))).toBe('dewbetter-export-2026-12-06.json');
});
