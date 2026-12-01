// Load something from the API, showing the offline cache's copy first (src/storage/cache.ts).
//
//   const products = useCachedResource('products', listProducts);
//   products.data      the latest copy: from the API, or from the cache until the API answers
//   products.offline   true when the API couldn't be reached and `data` is the cached copy
//   products.savedAt   when `data` was fetched (milliseconds since 1970)
//   products.refresh() fetch again, e.g. on pull-to-refresh

import { useCallback, useEffect, useRef, useState } from 'react';

import { ApiError, NetworkError } from '../api/client';
import { keyMatches, onCacheWrite, onInvalidate, readCache, writeCache } from '../storage/cache';

export type Resource<T> = {
  data: T | undefined;
  savedAt: number | undefined;
  loading: boolean;
  offline: boolean;
  error: string | undefined;
  notFound: boolean; // the API answered 404
  refresh: () => Promise<void>;
};

export function useCachedResource<T>(key: string, fetcher: () => Promise<T>): Resource<T> {
  const [data, setData] = useState<T>();
  const [savedAt, setSavedAt] = useState<number>();
  const [loading, setLoading] = useState(true);
  const [offline, setOffline] = useState(false);
  const [error, setError] = useState<string>();
  const [notFound, setNotFound] = useState(false);

  // Callers pass a new function on every render; keep the latest without refetching each time.
  // Updated after each render (refs mustn't change during render); declared before the effect
  // below, so it runs first.
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    fetcherRef.current = fetcher;
  });
  const mounted = useRef(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const fresh = await fetcherRef.current();
      await writeCache(key, fresh);
      if (!mounted.current) return;
      setData(fresh);
      setSavedAt(Date.now());
      setOffline(false);
      setError(undefined);
      setNotFound(false);
    } catch (caught) {
      if (!mounted.current) return;
      if (caught instanceof NetworkError) setOffline(true);
      else if (caught instanceof ApiError && caught.status === 404) setNotFound(true);
      else setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      if (mounted.current) setLoading(false);
    }
  }, [key]);

  useEffect(() => {
    mounted.current = true;
    // Show the cached copy straight away, then ask the API for a fresh one.
    readCache<T>(key)
      .then((cached) => {
        if (cached && mounted.current) {
          setData(cached.value);
          setSavedAt(cached.savedAt);
        }
      })
      .catch(() => {}) // a broken cache only means no instant copy
      .finally(() => refresh());
    const unsubscribe = onInvalidate((changed) => {
      if (keyMatches(changed, key)) refresh();
    });
    // Another screen fetched the same thing: show its fresh copy too.
    const unsubscribeWrites = onCacheWrite((written, value, at) => {
      if (written !== key || !mounted.current) return;
      setData(value as T);
      setSavedAt(at);
      setOffline(false);
      setNotFound(false);
    });
    return () => {
      mounted.current = false;
      unsubscribe();
      unsubscribeWrites();
    };
  }, [key, refresh]);

  return { data, savedAt, loading, offline, error, notFound, refresh };
}
