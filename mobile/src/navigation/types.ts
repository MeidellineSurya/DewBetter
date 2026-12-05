// Route names and the parameters each route takes. TypeScript then checks every
// navigation.navigate(...) call against these, so a typo or missing param fails to compile.
//
// Which routes exist depends on who is signed in (App.tsx):
//   signed out                  Welcome, CreateAccount, SignIn
//   signed in, no skin profile  ProfileSetup
//   signed in, with a profile   MainTabs, the screens pushed on top, and the sheets
//
// The tabs are Today, Shelf, Routines and You. The raised Scan button in the middle of the tab
// bar is an action, not a place: it opens the scan sheet (DECISION_LOG.md D-047).

import type { BottomTabScreenProps } from '@react-navigation/bottom-tabs';
import type { CompositeScreenProps, NavigatorScreenParams } from '@react-navigation/native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';

import type { EntryState } from '../lib/results';

export type MainTabParamList = {
  Today: undefined;
  Shelf: undefined;
  ScanTab: undefined; // never shown: pressing it opens the scan sheet
  Routines: undefined;
  You: undefined;
};

/** One line of a scanned list on its way to the shelf, with how sure the reading was. */
export type SaveLine = { name: string; state: EntryState };

export type RootStackParamList = {
  // Signed out
  Welcome: undefined;
  CreateAccount: undefined;
  SignIn: undefined;
  // Signed in, before the skin profile exists
  ProfileSetup: undefined;
  // Signed in
  MainTabs: NavigatorScreenParams<MainTabParamList>;
  ScanSheet: undefined;
  TypeList: undefined;
  // Reading a photo: the dew loader while the API reads it, then Results.
  Reading: { uri: string };
  // fresh: just scanned (a close button); otherwise reopened from history (a back button).
  Results: { scanId: string; fresh?: boolean };
  AllScans: undefined;
  SaveProduct: { lines: SaveLine[]; swatch: string };
  Product: { productId: string };
  // Without productId it creates a product by hand.
  ProductEdit: { productId?: string };
  Routine: { routineId: string };
  // Without productId the user picks which product to add.
  ScheduleRule: { routineId: string; productId?: string };
  // productId: after creating the routine, go straight on to add this product to it.
  NewRoutine: { productId?: string };
  EditProfile: undefined;
  GoogleCalendar: undefined;
  DisconnectGoogle: undefined;
  // Plan my week. Without planId it starts a new draft, for 7 days from firstDay (default today).
  PlanWeek: { planId?: string; firstDay?: string };
  PlanQuestion: { planId: string; questionId: string };
  PlanTrace: { planId: string };
  DeleteAccount: undefined;
  Source: { title: string; url: string };
  // One ingredient. name: as written on the label. position and total: where it sits on that
  // label; context: what the label is, e.g. "AHA toner" or "This scan".
  Ingredient: { ingredientId: string; name: string; position?: number; total?: number; context?: string };
};

// Props for a screen in the root stack.
export type RootStackScreenProps<T extends keyof RootStackParamList> = NativeStackScreenProps<
  RootStackParamList,
  T
>;

// Props for a tab screen. "Composite" because a tab can also navigate to routes
// in the parent stack, e.g. Today pushes Results.
export type MainTabScreenProps<T extends keyof MainTabParamList> = CompositeScreenProps<
  BottomTabScreenProps<MainTabParamList, T>,
  RootStackScreenProps<keyof RootStackParamList>
>;
