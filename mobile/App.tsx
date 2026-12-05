// App entry point. Every screen and route is declared in this file (see DECISION_LOG.md D-008).
//
// What shows depends on who is signed in (React Navigation's "auth flow" pattern: only the
// screens that make sense right now are declared, so there is no back button to a sign-in
// screen after signing in):
//
//   signed out                   Welcome, CreateAccount, SignIn
//   signed in, no skin profile   ProfileSetup (onboarding steps 2 and 3)
//   signed in, with a profile    MainTabs: Today, Shelf, Routines, You, with a raised Scan button
//                                that opens the scan sheet (D-047); pushed on top: Results,
//                                Product, Routine and the rest; sheets: scan, source, routines

import { DMMono_500Medium } from '@expo-google-fonts/dm-mono';
import { Figtree_400Regular, Figtree_500Medium, Figtree_600SemiBold, Figtree_700Bold } from '@expo-google-fonts/figtree';
import { InstrumentSerif_400Regular, InstrumentSerif_400Regular_Italic } from '@expo-google-fonts/instrument-serif';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { DefaultTheme, NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator, type NativeStackNavigationOptions } from '@react-navigation/native-stack';
import { useFonts } from 'expo-font';
import { StatusBar } from 'expo-status-bar';
import { ActivityIndicator, StyleSheet, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { getProfile } from './src/api/endpoints';
import { AuthProvider, useAuth } from './src/auth/AuthContext';
import Icon from './src/components/Icon';
import { useCachedResource } from './src/hooks/useCachedResource';
import TabBar from './src/navigation/TabBar';
import type { MainTabParamList, RootStackParamList } from './src/navigation/types';
import AllScansScreen from './src/screens/AllScansScreen';
import CreateAccountScreen from './src/screens/CreateAccountScreen';
import DeleteAccountScreen from './src/screens/DeleteAccountScreen';
import DisconnectGoogleScreen from './src/screens/DisconnectGoogleScreen';
import EditProfileScreen from './src/screens/EditProfileScreen';
import GoogleCalendarScreen from './src/screens/GoogleCalendarScreen';
import IngredientScreen from './src/screens/IngredientScreen';
import NewRoutineScreen from './src/screens/NewRoutineScreen';
import PlanQuestionScreen from './src/screens/PlanQuestionScreen';
import PlanTraceScreen from './src/screens/PlanTraceScreen';
import PlanWeekScreen from './src/screens/PlanWeekScreen';
import ProductEditScreen from './src/screens/ProductEditScreen';
import ProductScreen from './src/screens/ProductScreen';
import ProfileSetupScreen from './src/screens/ProfileSetupScreen';
import ReadingScreen from './src/screens/ReadingScreen';
import ResultsScreen from './src/screens/ResultsScreen';
import RoutineScreen from './src/screens/RoutineScreen';
import RoutinesScreen from './src/screens/RoutinesScreen';
import SaveProductScreen from './src/screens/SaveProductScreen';
import ScanSheetScreen from './src/screens/ScanSheetScreen';
import ScheduleRuleScreen from './src/screens/ScheduleRuleScreen';
import ShelfScreen from './src/screens/ShelfScreen';
import SignInScreen from './src/screens/SignInScreen';
import SourceScreen from './src/screens/SourceScreen';
import TodayScreen from './src/screens/TodayScreen';
import TypeListScreen from './src/screens/TypeListScreen';
import WelcomeScreen from './src/screens/WelcomeScreen';
import YouScreen from './src/screens/YouScreen';
import { colors, radius } from './src/theme';

const Stack = createNativeStackNavigator<RootStackParamList>();
const Tab = createBottomTabNavigator<MainTabParamList>();

const navigationTheme = {
  ...DefaultTheme,
  colors: { ...DefaultTheme.colors, primary: colors.primary, background: colors.bg },
};

// Every screen draws its own top bar (back or close), so native headers are off.
const noHeader: NativeStackNavigationOptions = { headerShown: false, contentStyle: { backgroundColor: colors.bg } };

// A short sheet that sizes to its content, with a grabber: the scan and source sheets.
const shortSheet: NativeStackNavigationOptions = {
  presentation: 'formSheet',
  sheetAllowedDetents: 'fitToContents',
  sheetGrabberVisible: true,
  sheetCornerRadius: radius.xl,
  contentStyle: { backgroundColor: colors.bg },
};

// A tall sheet for forms that scroll: saving a product, a routine's schedule, a new routine.
const tallSheet: NativeStackNavigationOptions = { presentation: 'modal', contentStyle: { backgroundColor: colors.bg } };

function Placeholder() {
  return null; // the Scan tab never shows: pressing it opens the scan sheet (TabBar.tsx)
}

function MainTabs() {
  return (
    <Tab.Navigator tabBar={(props) => <TabBar {...props} />} screenOptions={{ headerShown: false }}>
      <Tab.Screen name="Today" component={TodayScreen} />
      <Tab.Screen name="Shelf" component={ShelfScreen} />
      <Tab.Screen name="ScanTab" component={Placeholder} />
      <Tab.Screen name="Routines" component={RoutinesScreen} />
      <Tab.Screen name="You" component={YouScreen} />
    </Tab.Navigator>
  );
}

function Splash() {
  return (
    <View style={styles.splash}>
      <Icon name="drop" size={40} color={colors.primary} />
      <ActivityIndicator color={colors.primary} />
    </View>
  );
}

function SignedIn() {
  // A new account has no skin profile yet (the API answers 404): onboarding asks for one.
  // Offline with nothing cached, we can't tell, so the main app shows and works from cache.
  const profile = useCachedResource('profile', getProfile);
  if (!profile.data && !profile.notFound && !profile.offline && !profile.error) return <Splash />;

  return (
    <Stack.Navigator screenOptions={noHeader}>
      {profile.notFound ? (
        <Stack.Screen name="ProfileSetup" component={ProfileSetupScreen} />
      ) : (
        <>
          <Stack.Screen name="MainTabs" component={MainTabs} />
          <Stack.Screen name="Results" component={ResultsScreen} />
          <Stack.Screen name="AllScans" component={AllScansScreen} />
          <Stack.Screen name="Product" component={ProductScreen} />
          <Stack.Screen name="ProductEdit" component={ProductEditScreen} />
          <Stack.Screen name="Routine" component={RoutineScreen} />
          <Stack.Screen name="EditProfile" component={EditProfileScreen} />
          <Stack.Screen name="Ingredient" component={IngredientScreen} />
          <Stack.Screen name="GoogleCalendar" component={GoogleCalendarScreen} />
          <Stack.Screen name="PlanWeek" component={PlanWeekScreen} />
          <Stack.Screen name="PlanTrace" component={PlanTraceScreen} />
          <Stack.Screen name="PlanQuestion" component={PlanQuestionScreen} options={tallSheet} />
          <Stack.Screen name="DisconnectGoogle" component={DisconnectGoogleScreen} options={tallSheet} />
          <Stack.Screen name="DeleteAccount" component={DeleteAccountScreen} options={tallSheet} />
          <Stack.Screen name="ScanSheet" component={ScanSheetScreen} options={shortSheet} />
          <Stack.Screen name="Source" component={SourceScreen} options={shortSheet} />
          <Stack.Screen name="TypeList" component={TypeListScreen} options={tallSheet} />
          <Stack.Screen name="SaveProduct" component={SaveProductScreen} options={tallSheet} />
          <Stack.Screen name="ScheduleRule" component={ScheduleRuleScreen} options={tallSheet} />
          <Stack.Screen name="NewRoutine" component={NewRoutineScreen} options={tallSheet} />
          <Stack.Screen
            name="Reading"
            component={ReadingScreen}
            options={{ presentation: 'fullScreenModal', contentStyle: { backgroundColor: colors.primary } }}
          />
        </>
      )}
    </Stack.Navigator>
  );
}

function Root() {
  const { status, sessionEnded } = useAuth();
  if (status === 'loading') return <Splash />;
  if (status === 'signedIn') return <SignedIn />;
  return (
    // After the API ends a session, start on sign-in, which says why.
    <Stack.Navigator screenOptions={noHeader} initialRouteName={sessionEnded ? 'SignIn' : 'Welcome'}>
      <Stack.Screen name="Welcome" component={WelcomeScreen} />
      <Stack.Screen name="CreateAccount" component={CreateAccountScreen} />
      <Stack.Screen name="SignIn" component={SignInScreen} />
    </Stack.Navigator>
  );
}

export default function App() {
  // The design's three typefaces (D-046). Nothing renders until they load, so text never
  // flashes in the system font first.
  const [fontsLoaded] = useFonts({
    InstrumentSerif_400Regular,
    InstrumentSerif_400Regular_Italic,
    Figtree_400Regular,
    Figtree_500Medium,
    Figtree_600SemiBold,
    Figtree_700Bold,
    DMMono_500Medium,
  });

  return (
    <SafeAreaProvider>
      {fontsLoaded ? (
        <AuthProvider>
          <NavigationContainer theme={navigationTheme}>
            <Root />
          </NavigationContainer>
        </AuthProvider>
      ) : (
        <View style={styles.splash} />
      )}
      <StatusBar style="dark" />
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  splash: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 16,
    backgroundColor: colors.bg,
  },
});
