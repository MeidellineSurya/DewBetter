// Where the sign-in tokens live (DECISION_LOG.md D-040).
//
// - The access token (valid 15 minutes) stays in memory only. It is gone when the app quits.
// - The refresh token (valid 30 days, single use) is kept in the iOS Keychain / Android
//   Keystore through expo-secure-store, so the user stays signed in between launches.
//   It is never written to SQLite or AsyncStorage.

import * as SecureStore from 'expo-secure-store';

import type { TokenPair } from '../api/types';

const REFRESH_TOKEN_KEY = 'dewbetter.refresh_token';

let accessToken: string | null = null;

export function getAccessToken(): string | null {
  return accessToken;
}

export async function saveTokens(tokens: TokenPair): Promise<void> {
  accessToken = tokens.access_token;
  await SecureStore.setItemAsync(REFRESH_TOKEN_KEY, tokens.refresh_token);
}

export async function loadRefreshToken(): Promise<string | null> {
  return SecureStore.getItemAsync(REFRESH_TOKEN_KEY);
}

export async function clearTokens(): Promise<void> {
  accessToken = null;
  await SecureStore.deleteItemAsync(REFRESH_TOKEN_KEY);
}
