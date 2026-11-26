// Route names and the parameters each route takes. TypeScript then checks every
// navigation.navigate(...) call against these, so a typo or missing param fails to compile.
//
// Which routes exist depends on who is signed in (App.tsx):
//   signed out                  Welcome
//   signed in, no skin profile  ProfileSetup
//   signed in, with a profile   MainTabs and the screens pushed on top of them

import type { BottomTabScreenProps } from '@react-navigation/bottom-tabs';
import type { CompositeScreenProps, NavigatorScreenParams } from '@react-navigation/native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';

export type MainTabParamList = {
  Scan: undefined;
  Products: undefined;
  Routines: undefined;
  Calendar: undefined;
  Profile: undefined;
};

export type RootStackParamList = {
  Welcome: undefined;
  ProfileSetup: undefined;
  MainTabs: NavigatorScreenParams<MainTabParamList>;
  Results: { scanId: string };
  Product: { productId: string };
  // Without productId it creates a product, optionally filled in from a scan.
  ProductEdit: { productId?: string; name?: string; ingredients?: string[] };
  Routine: { routineId: string };
  // Without productId the user picks which product to add.
  ScheduleRule: { routineId: string; productId?: string };
};

// Props for a screen in the root stack.
export type RootStackScreenProps<T extends keyof RootStackParamList> = NativeStackScreenProps<
  RootStackParamList,
  T
>;

// Props for a tab screen. "Composite" because a tab can also navigate to routes
// in the parent stack, e.g. Scan pushes Results.
export type MainTabScreenProps<T extends keyof MainTabParamList> = CompositeScreenProps<
  BottomTabScreenProps<MainTabParamList, T>,
  RootStackScreenProps<keyof RootStackParamList>
>;
