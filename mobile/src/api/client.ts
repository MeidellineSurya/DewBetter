// The one place the app talks to the API: base URL, JSON, sign-in tokens, timeouts, errors.
//
// Every call goes through request(). If the API answers 401 (the 15-minute access token
// expired), it uses the stored refresh token to get a new pair, then retries the call once.
// Several calls failing at the same moment share one refresh, because a refresh token works
// only once (DECISION_LOG.md D-017).

import { clearTokens, getAccessToken, loadRefreshToken, saveTokens } from '../auth/tokens';
import type { TokenPair } from './types';

// EXPO_PUBLIC_* variables are inlined into the bundle by Expo at build time.
// localhost works in the iOS simulator, which shares the Mac's network.
// A physical phone needs the Mac's LAN IP, e.g. EXPO_PUBLIC_API_URL=http://192.168.1.20:8000.
// The Android emulator reaches the Mac at http://10.0.2.2:8000.
export const API_BASE_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';

const DEFAULT_TIMEOUT_MS = 15_000;

/** The API answered, with an error status. `message` is readable by a person. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

/** No answer at all: offline, the server is down, or it took too long. */
export class NetworkError extends Error {
  constructor(message = "Can't reach DewBetter. Check your connection.") {
    super(message);
    this.name = 'NetworkError';
  }
}

export type RequestOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  json?: unknown; // sent as a JSON body
  form?: FormData; // sent as multipart/form-data (photo uploads)
  auth?: boolean; // send the access token; default true
  timeoutMs?: number;
};

// Called when the session can't be renewed, so the app can show the sign-in screen.
let onSessionExpired: () => void = () => {};
export function setSessionExpiredHandler(handler: () => void): void {
  onSessionExpired = handler;
}

async function send(path: string, options: RequestOptions, token: string | null): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  let body: string | FormData | undefined;
  if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.json);
  } else if (options.form) {
    body = options.form; // fetch sets the multipart boundary header itself
  }

  // fetch has no timeout of its own; abort it ourselves so the UI never waits forever.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  try {
    return await fetch(`${API_BASE_URL}${path}`, {
      method: options.method ?? 'GET',
      headers,
      body,
      signal: controller.signal,
    });
  } catch (cause) {
    // The user sees one message for every network failure; the cause goes to the dev log.
    if (__DEV__) console.warn(`${options.method ?? 'GET'} ${path} failed:`, cause);
    throw new NetworkError();
  } finally {
    clearTimeout(timer);
  }
}

/** FastAPI errors are {"detail": "text"} or, for invalid input, {"detail": [{"msg": ...}]}. */
async function toApiError(response: Response): Promise<ApiError> {
  let message = `Something went wrong (${response.status}).`;
  try {
    const body = await response.json();
    if (typeof body.detail === 'string') message = body.detail;
    else if (Array.isArray(body.detail) && body.detail[0]?.msg) message = body.detail[0].msg;
  } catch {
    // Not JSON: keep the generic message.
  }
  return new ApiError(response.status, message);
}

let refreshInFlight: Promise<boolean> | null = null;

/**
 * Swap the stored refresh token for a new pair. Resolves false if the session is over (no
 * token, or the API refused it); throws NetworkError if the API couldn't be reached, which
 * doesn't end the session.
 */
export function refreshSession(): Promise<boolean> {
  refreshInFlight ??= (async () => {
    try {
      const refreshToken = await loadRefreshToken();
      if (!refreshToken) return false;
      const response = await send(
        '/auth/refresh',
        { method: 'POST', json: { refresh_token: refreshToken } },
        null,
      );
      if (!response.ok) {
        await clearTokens();
        return false;
      }
      await saveTokens((await response.json()) as TokenPair);
      return true;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const auth = options.auth ?? true;
  let response = await send(path, options, auth ? getAccessToken() : null);

  if (auth && response.status === 401) {
    if (!(await refreshSession())) {
      onSessionExpired();
      throw new ApiError(401, 'Your session has ended. Please sign in again.');
    }
    response = await send(path, options, getAccessToken());
  }

  if (!response.ok) throw await toApiError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
