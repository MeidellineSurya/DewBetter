// Offline cache: the last copy of everything the app has shown, in SQLite (DECISION_LOG.md D-041).
//
// One table of key -> JSON, e.g. "products" -> the product list, "scan:<id>" -> one scan.
// Screens read it through useCachedResource(), which shows the cached copy at once and then
// refreshes it from the API. Without a connection, the cached copy stays on screen, marked as
// offline. Changes (saving a product, a new scan) need a connection; they aren't queued.
// The cache holds one user's data, so signing out empties it.

import * as SQLite from 'expo-sqlite';

export { keyMatches } from '../lib/cacheKeys';

let database: Promise<SQLite.SQLiteDatabase> | null = null;

function open(): Promise<SQLite.SQLiteDatabase> {
  database ??= (async () => {
    const db = await SQLite.openDatabaseAsync('dewbetter-cache.db');
    await db.execAsync(
      'CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY NOT NULL, json TEXT NOT NULL, saved_at INTEGER NOT NULL);',
    );
    return db;
  })();
  return database;
}

export type Cached<T> = { value: T; savedAt: number };

export async function readCache<T>(key: string): Promise<Cached<T> | null> {
  const row = await (await open()).getFirstAsync<{ json: string; saved_at: number }>(
    'SELECT json, saved_at FROM cache WHERE key = ?',
    key,
  );
  return row ? { value: JSON.parse(row.json) as T, savedAt: row.saved_at } : null;
}

export async function writeCache(key: string, value: unknown): Promise<void> {
  const savedAt = Date.now();
  await (await open()).runAsync(
    'INSERT OR REPLACE INTO cache (key, json, saved_at) VALUES (?, ?, ?)',
    key,
    JSON.stringify(value),
    savedAt,
  );
  for (const listener of writeListeners) listener(key, value, savedAt);
}

type WriteListener = (key: string, value: unknown, savedAt: number) => void;
const writeListeners = new Set<WriteListener>();

/**
 * Hear about every fresh copy. Tabs stay mounted, so without this a screen would keep showing
 * older data than the screen the person just came back from. Returns the unsubscribe function.
 */
export function onCacheWrite(listener: WriteListener): () => void {
  writeListeners.add(listener);
  return () => writeListeners.delete(listener);
}

export async function clearCache(): Promise<void> {
  await (await open()).runAsync('DELETE FROM cache');
}

// --- telling screens that data changed -----------------------------------------------------

type Listener = (key: string) => void;
const listeners = new Set<Listener>();

/** Subscribe to invalidate() calls. Returns the unsubscribe function. */
export function onInvalidate(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * Tell every screen showing these keys to reload them, e.g. after saving a product:
 * invalidate('products', 'conflicts'). A key ending in ':' matches every key with that prefix,
 * so invalidate('product:') reloads every open product screen.
 */
export function invalidate(...keys: string[]): void {
  for (const listener of listeners) {
    for (const key of keys) listener(key);
  }
}
