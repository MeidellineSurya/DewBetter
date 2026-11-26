// The API client: tokens, the 401 -> refresh -> retry flow, and error handling.

import { ApiError, NetworkError, request, setSessionExpiredHandler } from '../src/api/client';
import { getAccessToken, saveTokens } from '../src/auth/tokens';

// A Keychain stand-in: expo-secure-store is native code that doesn't exist under Jest.
jest.mock('expo-secure-store', () => {
  const store = new Map<string, string>();
  return {
    setItemAsync: async (key: string, value: string) => void store.set(key, value),
    getItemAsync: async (key: string) => store.get(key) ?? null,
    deleteItemAsync: async (key: string) => void store.delete(key),
  };
});

type Reply = { status: number; body?: unknown };
type Call = { url: string; init: RequestInit };

let calls: Call[];
let replies: (call: Call) => Reply;

beforeEach(async () => {
  calls = [];
  globalThis.fetch = jest.fn(async (url: string, init: RequestInit) => {
    const call = { url, init };
    calls.push(call);
    const { status, body } = replies(call);
    return { ok: status < 400, status, json: async () => body } as Response;
  }) as unknown as typeof fetch;
  await saveTokens({ access_token: 'old-access', refresh_token: 'refresh-1', token_type: 'bearer', expires_in: 900 });
});

const auth = (call: Call) => (call.init.headers as Record<string, string>).Authorization;
const newPair = { access_token: 'new-access', refresh_token: 'refresh-2', token_type: 'bearer', expires_in: 900 };

test('sends the access token and parses JSON', async () => {
  replies = () => ({ status: 200, body: { ok: true } });

  await expect(request('/profile')).resolves.toEqual({ ok: true });
  expect(auth(calls[0])).toBe('Bearer old-access');
});

test('an expired access token is refreshed once and the call retried', async () => {
  replies = (call) => {
    if (call.url.endsWith('/auth/refresh')) return { status: 200, body: newPair };
    return auth(call) === 'Bearer new-access' ? { status: 200, body: ['product'] } : { status: 401 };
  };

  await expect(request('/products')).resolves.toEqual(['product']);
  expect(calls.map((c) => c.url.replace('http://localhost:8000', ''))).toEqual([
    '/products',
    '/auth/refresh',
    '/products',
  ]);
  expect(getAccessToken()).toBe('new-access');
});

test('calls failing together share one refresh, since a refresh token works once', async () => {
  replies = (call) => {
    if (call.url.endsWith('/auth/refresh')) return { status: 200, body: newPair };
    return auth(call) === 'Bearer new-access' ? { status: 200, body: [] } : { status: 401 };
  };

  await Promise.all([request('/products'), request('/routines'), request('/scans')]);

  expect(calls.filter((c) => c.url.endsWith('/auth/refresh'))).toHaveLength(1);
});

test('a refused refresh ends the session', async () => {
  const expired = jest.fn();
  setSessionExpiredHandler(expired);
  replies = (call) => (call.url.endsWith('/auth/refresh') ? { status: 401 } : { status: 401 });

  await expect(request('/profile')).rejects.toMatchObject({ status: 401 });
  expect(expired).toHaveBeenCalledTimes(1);
  expect(getAccessToken()).toBeNull();
});

test('no answer at all is a NetworkError, so screens can fall back to the cache', async () => {
  globalThis.fetch = jest.fn(async () => {
    throw new TypeError('Network request failed');
  }) as unknown as typeof fetch;

  await expect(request('/products')).rejects.toBeInstanceOf(NetworkError);
});

test("the API's error detail becomes the message", async () => {
  replies = () => ({ status: 413, body: { detail: 'Photo is larger than 10 MB' } });
  await expect(request('/scans')).rejects.toEqual(new ApiError(413, 'Photo is larger than 10 MB'));

  replies = () => ({ status: 422, body: { detail: [{ msg: 'String should have at least 12 characters' }] } });
  await expect(request('/auth/register', { auth: false })).rejects.toMatchObject({
    message: 'String should have at least 12 characters',
  });
});

test('calls marked auth: false never send a token or refresh', async () => {
  replies = () => ({ status: 401, body: { detail: 'Wrong email or password' } });

  await expect(request('/auth/login', { method: 'POST', json: {}, auth: false })).rejects.toMatchObject({
    status: 401,
  });
  expect(auth(calls[0])).toBeUndefined();
  expect(calls).toHaveLength(1);
});
