// Who is signed in, shared with every screen (DECISION_LOG.md D-040).
//
// On launch: if a refresh token is stored, swap it for a fresh pair. If the API can't be
// reached, the user still counts as signed in, so the offline cache can show their data;
// the first request that does reach the API renews the session then.

import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from 'react';

import { NetworkError, refreshSession, setSessionExpiredHandler } from '../api/client';
import * as api from '../api/endpoints';
import type { TokenPair } from '../api/types';
import { clearCache } from '../storage/cache';
import { clearTokens, loadRefreshToken, saveTokens } from './tokens';

export type AuthStatus = 'loading' | 'signedOut' | 'signedIn';

type AuthValue = {
  status: AuthStatus;
  // True when the API ended the session (a refresh token expired or was revoked), so the
  // sign-in screen can say why instead of looking like a fresh start.
  sessionEnded: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [sessionEnded, setSessionEnded] = useState(false);

  // The cache holds one user's data, so it is emptied whenever a session starts or ends. Without
  // that, someone signing in could briefly see the previous account's cached products.
  const startSession = useCallback(async (tokens: TokenPair) => {
    await clearCache();
    await saveTokens(tokens);
    setSessionEnded(false);
    setStatus('signedIn');
  }, []);

  const endSession = useCallback(async () => {
    await clearTokens();
    await clearCache();
    setStatus('signedOut');
  }, []);

  useEffect(() => {
    setSessionExpiredHandler(() => {
      setSessionEnded(true);
      endSession();
    });
    (async () => {
      if (!(await loadRefreshToken())) {
        await endSession(); // no session, so any cached data belongs to nobody signed in
        return;
      }
      try {
        if (await refreshSession()) setStatus('signedIn');
        else await endSession();
      } catch (error) {
        // Offline at launch: keep the session and show cached data.
        if (error instanceof NetworkError) setStatus('signedIn');
        else await endSession();
      }
    })();
  }, [endSession]);

  const signIn = useCallback(
    async (email: string, password: string) => startSession(await api.login(email, password)),
    [startSession],
  );

  const register = useCallback(
    async (email: string, password: string) => startSession(await api.register(email, password)),
    [startSession],
  );

  const signOut = useCallback(async () => {
    const refreshToken = await loadRefreshToken();
    if (refreshToken) {
      // Revoke it on the server too. If that fails (offline), the local sign-out still happens
      // and the token expires on its own within 30 days.
      await api.logout(refreshToken).catch(() => {});
    }
    await endSession();
  }, [endSession]);

  return (
    <AuthContext.Provider value={{ status, sessionEnded, signIn, register, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>');
  return value;
}
