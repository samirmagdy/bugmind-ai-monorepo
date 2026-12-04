import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { decodeStoredToken, obfuscate } from '../utils/StorageObfuscator';
import { apiRequest, readJsonResponse, throwApiErrorResponse } from '../services/api';
import { AuthRefreshRequestPayload, AuthTokenResponsePayload } from '../services/contracts';
import { View } from '../types';
import { AuthContext } from './auth-context';
import { normalizeApiBase, DEFAULT_API_BASE } from '../utils/url';

export const AuthProvider: React.FC<{ children: React.ReactNode, logDebug: (tag: string, msg: string) => void }> = ({ children, logDebug }) => {
  const [globalView, setGlobalView] = useState<View>('auth');
  const [initializing, setInitializing] = useState(true);
  const [authToken, setAuthToken] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState<string | null>(null);
  const [storageLoaded, setStorageLoaded] = useState(false);
  const [apiBase, setApiBase] = useState(DEFAULT_API_BASE);

  // Keep credentials out of the shared context memo — local component state / refs only.
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [resetCode, setResetCode] = useState('');
  const [authMode, setAuthMode] = useState<'login' | 'register' | 'forgot' | 'reset'>('login');
  // Session-first: Remember Me defaults off and never persists JWTs to local storage.
  const [rememberMe, setRememberMe] = useState(false);
  const refreshInFlightRef = useRef<Promise<string | null> | null>(null);

  const setGlobalViewWithLog = useCallback((view: View) => {
    logDebug('VIEW-CHG', `Transitioning to ${view.toUpperCase()}`);
    setGlobalView(view);
  }, [logDebug]);

  useEffect(() => {
    logDebug('AUTH-INIT', 'Checking storage for existing session...');
    chrome.storage.local.get(['bugmind_api_base', 'bugmind_email', 'bugmind_remember_me'], (local) => {
      if (local.bugmind_api_base) {
        const normalized = normalizeApiBase(local.bugmind_api_base as string);
        setApiBase(normalized);
        if (normalized !== local.bugmind_api_base) {
          chrome.storage.local.set({ bugmind_api_base: normalized });
        }
      }
      if (local.bugmind_email) setEmail(local.bugmind_email as string);
      if (local.bugmind_remember_me !== undefined) setRememberMe(Boolean(local.bugmind_remember_me));

      // Purge any legacy JWTs from local storage (session-first policy).
      chrome.storage.local.remove(['bugmind_token', 'bugmind_refresh_token']);

      chrome.storage.session.get(['bugmind_token', 'bugmind_refresh_token'], (session) => {
        const token = decodeStoredToken(session.bugmind_token as string | undefined);
        const refreshed = decodeStoredToken(session.bugmind_refresh_token as string | undefined);

        if (token) {
          setAuthToken(token);
          if (refreshed) setRefreshToken(refreshed);
          logDebug('AUTH-LOAD', 'Token found (session). Verifying...');
        } else {
          logDebug('AUTH-LOAD', 'No session token found.');
          setGlobalView('auth');
          setInitializing(false);
        }
        setStorageLoaded(true);
      });
    });
  }, [logDebug]);

  const handleLogout = useCallback((clearSessions: () => void) => {
    chrome.storage.local.remove(['bugmind_token', 'bugmind_refresh_token'], () => {
      chrome.storage.session.remove(['bugmind_token', 'bugmind_refresh_token'], () => {
        setAuthToken(null);
        setRefreshToken(null);
        setPassword('');
        setConfirmPassword('');
        setResetCode('');
        clearSessions();
        setGlobalViewWithLog('auth');
        logDebug('LOGOUT', 'Logged out and cleared auth tokens');
      });
    });
  }, [logDebug, setGlobalViewWithLog]);

  const refreshSession = useCallback(async (): Promise<string | null> => {
    if (!refreshToken) return null;
    if (refreshInFlightRef.current) {
      return refreshInFlightRef.current;
    }

    const run = (async (): Promise<string | null> => {
      try {
        const payload: AuthRefreshRequestPayload = { refresh_token: refreshToken };
        const res = await apiRequest(`${apiBase}/auth/refresh`, {
          method: 'POST',
          body: JSON.stringify(payload),
          timeoutMs: 10000,
          onDebug: logDebug
        });
        if (!res.ok) {
          await throwApiErrorResponse(res, `Refresh failed (${res.status})`);
        }
        const data = await readJsonResponse<AuthTokenResponsePayload>(res);
        const secureAccessToken = obfuscate(data.access_token);
        const secureRefreshToken = obfuscate(data.refresh_token);
        setAuthToken(data.access_token);
        setRefreshToken(data.refresh_token);
        chrome.storage.session.set({ bugmind_token: secureAccessToken, bugmind_refresh_token: secureRefreshToken });
        // Never persist JWTs to local storage — rememberMe only keeps email preference.
        chrome.storage.local.remove(['bugmind_token', 'bugmind_refresh_token']);
        chrome.storage.local.set({ bugmind_remember_me: rememberMe, bugmind_email: email });
        return data.access_token;
      } catch (err) {
        chrome.storage.local.remove(['bugmind_token', 'bugmind_refresh_token']);
        chrome.storage.session.remove(['bugmind_token', 'bugmind_refresh_token']);
        setAuthToken(null);
        setRefreshToken(null);
        setGlobalViewWithLog('auth');
        logDebug('AUTH-REFRESH-ERR', String(err));
        return null;
      } finally {
        refreshInFlightRef.current = null;
      }
    })();

    refreshInFlightRef.current = run;
    return run;
  }, [apiBase, email, logDebug, refreshToken, rememberMe, setGlobalViewWithLog]);

  const value = useMemo(() => ({
    globalView, setGlobalView: setGlobalViewWithLog,
    initializing, setInitializing,
    authToken, setAuthToken,
    refreshToken, setRefreshToken,
    refreshSession,
    storageLoaded,
    apiBase,
    setApiBase: (url: string) => setApiBase(normalizeApiBase(url)),
    email, setEmail,
    password, setPassword,
    confirmPassword, setConfirmPassword,
    resetCode, setResetCode,
    authMode, setAuthMode,
    rememberMe, setRememberMe,
    handleLogout
  }), [
    globalView, setGlobalViewWithLog,
    initializing, authToken, refreshToken, refreshSession,
    storageLoaded, apiBase, email,
    password, confirmPassword, resetCode,
    authMode, rememberMe,
    handleLogout
  ]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};
