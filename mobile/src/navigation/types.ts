// Route names and the parameters each route takes. TypeScript then checks every
// navigation.navigate(...) call against these, so a typo or missing param fails to compile.

import type { BottomTabScreenProps } from '@react-navigation/bottom-tabs';
import type { CompositeScreenProps, NavigatorScreenParams } from '@react-navigation/native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';

export type MainTabParamList = {
  Scan: undefined;
  Routine: undefined;
  Calendar: undefined;
};

export type RootStackParamList = {
  Onboarding: undefined;
  MainTabs: NavigatorScreenParams<MainTabParamList>;
  Results: { scanId: string };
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
