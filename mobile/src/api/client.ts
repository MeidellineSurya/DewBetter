// Minimal API client. Grows into typed calls for /scan, /profile and /routine in later phases.

// EXPO_PUBLIC_* variables are inlined into the bundle by Expo at build time.
// localhost works in the iOS simulator, which shares the Mac's network.
// A physical phone needs the Mac's LAN IP, e.g. EXPO_PUBLIC_API_URL=http://192.168.1.20:8000.
// The Android emulator reaches the Mac at http://10.0.2.2:8000.
export const API_BASE_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';

export type BackendStatus = 'ok' | 'unreachable';

export async function checkBackendHealth(timeoutMs = 3000): Promise<BackendStatus> {
  // fetch has no timeout of its own; abort it ourselves so the UI never waits forever.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_BASE_URL}/health`, { signal: controller.signal });
    return response.ok ? 'ok' : 'unreachable';
  } catch {
    return 'unreachable';
  } finally {
    clearTimeout(timer);
  }
}
