// Which cache keys an invalidate() call refers to. Pure, so it can be unit tested.

/**
 * True if `changed` refers to `key`: the same key, or, when `changed` ends in ':', any key
 * starting with it. So 'product:' matches 'product:123' and every other product.
 */
export function keyMatches(changed: string, key: string): boolean {
  return changed.endsWith(':') ? key.startsWith(changed) : key === changed;
}
