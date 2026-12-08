// One typed function per API endpoint the app uses. Screens call these, never fetch directly.

import { File } from 'expo-file-system';

import { request } from './client';
import type {
  AnalysisOut,
  CalendarOut,
  CalendarPreferences,
  ConflictOut,
  DisconnectOut,
  IngredientOut,
  PlanOut,
  PlanStepOut,
  ProductIn,
  ProductOut,
  ProductUpdate,
  ProfileIn,
  ProfileOut,
  RoutineIn,
  RoutineOut,
  ScanOut,
  ScanWithAnalysisOut,
  ScheduleRuleIn,
  ScheduleRuleOut,
  TokenPair,
} from './types';

// A scan waits for OCR and the cleanup model: usually 1 to 4 seconds on the M5 (README),
// longer on the first scan after the model unloads. Allow for a slow network on top.
const SCAN_TIMEOUT_MS = 60_000;
// The API waits for Google, and tries again when Google is busy.
const GOOGLE_TIMEOUT_MS = 45_000;

// --- auth --------------------------------------------------------------------------------------

export const register = (email: string, password: string) =>
  request<TokenPair>('/auth/register', { method: 'POST', json: { email, password }, auth: false });

export const login = (email: string, password: string) =>
  request<TokenPair>('/auth/login', { method: 'POST', json: { email, password }, auth: false });

export const logout = (refreshToken: string) =>
  request<void>('/auth/logout', {
    method: 'POST',
    json: { refresh_token: refreshToken },
    auth: false,
  });

// --- profile -----------------------------------------------------------------------------------

export const getProfile = () => request<ProfileOut>('/profile');
export const putProfile = (profile: ProfileIn) =>
  request<ProfileOut>('/profile', { method: 'PUT', json: profile });

// --- scans ---------------------------------------------------------------------------------

/** Upload a label photo. `uri` is a local file from the camera or photo library. */
export function scanPhoto(uri: string) {
  // In Expo SDK 58 the global fetch is expo/fetch. It uploads a File from expo-file-system,
  // and rejects React Native's older {uri, name, type} form parts (DECISION_LOG.md D-045).
  // The File takes its name and type from the picker's file, e.g. "<uuid>.jpg".
  const form = new FormData();
  form.append('image', new File(uri));
  return request<ScanWithAnalysisOut>('/scans', {
    method: 'POST',
    form,
    timeoutMs: SCAN_TIMEOUT_MS,
  });
}

export const scanText = (text: string) =>
  request<ScanWithAnalysisOut>('/scans/text', { method: 'POST', json: { text } });

export const listScans = () => request<ScanOut[]>('/scans?limit=20');
export const getScan = (id: string) => request<ScanWithAnalysisOut>(`/scans/${id}`);

// --- products ------------------------------------------------------------------------------

export const listProducts = () => request<ProductOut[]>('/products');
export const getProduct = (id: string) => request<ProductOut>(`/products/${id}`);
export const getProductAnalysis = (id: string) =>
  request<AnalysisOut>(`/products/${id}/analysis`);
export const createProduct = (product: ProductIn) =>
  request<ProductOut>('/products', { method: 'POST', json: product });
export const updateProduct = (id: string, changes: ProductUpdate) =>
  request<ProductOut>(`/products/${id}`, { method: 'PATCH', json: changes });
export const deleteProduct = (id: string) =>
  request<void>(`/products/${id}`, { method: 'DELETE' });

// --- routines ------------------------------------------------------------------------------

export const listRoutines = () => request<RoutineOut[]>('/routines');
export const getRoutine = (id: string) => request<RoutineOut>(`/routines/${id}`);
export const updateRoutine = (id: string, changes: Partial<RoutineIn>) =>
  request<RoutineOut>(`/routines/${id}`, { method: 'PATCH', json: changes });
export const createRoutine = (routine: RoutineIn) =>
  request<RoutineOut>('/routines', { method: 'POST', json: routine });
export const deleteRoutine = (id: string) =>
  request<void>(`/routines/${id}`, { method: 'DELETE' });
export const setScheduleRule = (routineId: string, productId: string, rule: ScheduleRuleIn) =>
  request<ScheduleRuleOut>(`/routines/${routineId}/products/${productId}`, {
    method: 'PUT',
    json: rule,
  });
export const removeFromRoutine = (routineId: string, productId: string) =>
  request<void>(`/routines/${routineId}/products/${productId}`, { method: 'DELETE' });
/** Set the application order: every product in the routine, once each. */
export const setRoutineOrder = (routineId: string, productIds: string[]) =>
  request<RoutineOut>(`/routines/${routineId}/order`, { method: 'PUT', json: { product_ids: productIds } });

// --- ingredients ---------------------------------------------------------------------------

export const getIngredient = (id: string) => request<IngredientOut>(`/ingredients/${id}`);

// --- never-together marks ------------------------------------------------------------------

export const listConflicts = () => request<ConflictOut[]>('/conflicts');

// --- Google Calendar -------------------------------------------------------------------------

export const getCalendar = () => request<CalendarOut>('/calendar');
export const setCalendarPreferences = (preferences: CalendarPreferences & { time_zone: string }) =>
  request<CalendarOut>('/calendar/preferences', { method: 'PUT', json: preferences });
export const startGoogle = (returnUrl: string) =>
  request<{ authorization_url: string }>('/calendar/google/start', {
    method: 'POST',
    json: { return_url: returnUrl },
  });
export const completeGoogle = (answer: { state: string; code: string; time_zone: string }) =>
  request<CalendarOut>('/calendar/google/complete', { method: 'POST', json: answer, timeoutMs: GOOGLE_TIMEOUT_MS });
export const disconnectGoogle = (removeCalendar: boolean) =>
  request<DisconnectOut>('/calendar/google/disconnect', {
    method: 'POST',
    json: { remove_calendar: removeCalendar },
    timeoutMs: GOOGLE_TIMEOUT_MS,
  });

// --- planning the week ---------------------------------------------------------------------

/** Start a draft for 7 days from firstDay (today if left out), planned around the person's
 * wishes in their own words. The planner runs on the server; poll getPlan until the status
 * leaves "drafting". */
export const startPlan = (timeZone: string, firstDay?: string, wishes?: string) =>
  request<PlanOut>('/plans', {
    method: 'POST',
    json: {
      time_zone: timeZone,
      ...(firstDay ? { first_day: firstDay } : {}),
      ...(wishes?.trim() ? { wishes: wishes.trim() } : {}),
    },
  });
export const getPlan = (id: string) => request<PlanOut>(`/plans/${id}`);
/** The approved plan in force today; a 404 when there's none. */
export const getCurrentPlan = () => request<PlanOut>('/plans/current');
export const answerQuestion = (planId: string, questionId: string, choice: number, pickedTime?: string) =>
  request<PlanOut>(`/plans/${planId}/answers`, {
    method: 'POST',
    json: pickedTime
      ? { question_id: questionId, choice, picked_time: pickedTime }
      : { question_id: questionId, choice },
  });
export const approvePlan = (id: string) => request<PlanOut>(`/plans/${id}/approve`, { method: 'POST' });
export const copyPlan = (id: string) => request<PlanOut>(`/plans/${id}/copy`, { method: 'POST' });
export const getPlanTrace = (id: string) => request<PlanStepOut[]>(`/plans/${id}/trace`);

// --- your data ---------------------------------------------------------------------------------

/** Everything DewBetter holds about you, as one JSON document (DECISION_LOG.md D-060). */
export const exportAccount = () => request<Record<string, unknown>>('/account/export');
/** Delete the account. The password is asked again; Google's side is handled first. */
export const deleteAccount = (password: string, removeGoogleCalendar: boolean) =>
  request<{ google_calendar_removed: boolean }>('/account', {
    method: 'DELETE',
    json: { password, remove_google_calendar: removeGoogleCalendar },
    timeoutMs: GOOGLE_TIMEOUT_MS,
  });
