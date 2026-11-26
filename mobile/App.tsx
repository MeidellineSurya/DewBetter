// App entry point. Every screen and route is declared in this file (see DECISION_LOG.md D-008).
//
// What shows depends on who is signed in (React Navigation's "auth flow" pattern: only the
// screens that make sense right now are declared, so there is no back button to a sign-in
// screen after signing in):
//
//   signed out                   Welcome (sign in or create an account)
//   signed in, no skin profile   ProfileSetup (onboarding, step 2)
//   signed in, with a profile    MainTabs: Scan, Products, Routines, Calendar, Profile
//                                and on top of them: Results, Product, ProductEdit,
//                                Routine, ScheduleRule

import Ionicons from '@expo/vector-icons/Ionicons';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { DefaultTheme, NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { StatusBar } from 'expo-status-bar';
import type { ComponentProps } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { getProfile } from './src/api/endpoints';
import { AuthProvider, useAuth } from './src/auth/AuthContext';
import { useCachedResource } from './src/hooks/useCachedResource';
import type { MainTabParamList, RootStackParamList } from './src/navigation/types';
import CalendarScreen from './src/screens/CalendarScreen';
import ProductEditScreen from './src/screens/ProductEditScreen';
import ProductScreen from './src/screens/ProductScreen';
import ProductsScreen from './src/screens/ProductsScreen';
import ProfileScreen from './src/screens/ProfileScreen';
import ProfileSetupScreen from './src/screens/ProfileSetupScreen';
import ResultsScreen from './src/screens/ResultsScreen';
import RoutineScreen from './src/screens/RoutineScreen';
import RoutinesScreen from './src/screens/RoutinesScreen';
import ScanScreen from './src/screens/ScanScreen';
import ScheduleRuleScreen from './src/screens/ScheduleRuleScreen';
import WelcomeScreen from './src/screens/WelcomeScreen';
import { colors } from './src/theme';

const Stack = createNativeStackNavigator<RootStackParamList>();
const Tab = createBottomTabNavigator<MainTabParamList>();

type IconName = ComponentProps<typeof Ionicons>['name'];
const TAB_ICONS: Record<keyof MainTabParamList, IconName> = {
  Scan: 'scan-outline',
  Products: 'flask-outline',
  Routines: 'repeat-outline',
  Calendar: 'calendar-outline',
  Profile: 'person-circle-outline',
};

const navigationTheme = {
  ...DefaultTheme,
  colors: { ...DefaultTheme.colors, primary: colors.primary, background: colors.background },
};

function MainTabs() {
  return (
    <Tab.Navigator
      screenOptions={({ route }) => ({
        headerShown: false,
        tabBarActiveTintColor: colors.primary,
        tabBarIcon: ({ color, size }) => (
          <Ionicons name={TAB_ICONS[route.name]} size={size} color={color} />
        ),
      })}
    >
      <Tab.Screen name="Scan" component={ScanScreen} />
      <Tab.Screen name="Products" component={ProductsScreen} />
      <Tab.Screen name="Routines" component={RoutinesScreen} />
      <Tab.Screen name="Calendar" component={CalendarScreen} />
      <Tab.Screen name="Profile" component={ProfileScreen} />
    </Tab.Navigator>
  );
}

function Splash() {
  return (
    <View style={styles.splash}>
      <Text style={styles.brand}>DewBetter</Text>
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
    <Stack.Navigator screenOptions={{ headerTintColor: colors.primary, headerBackTitle: 'Back' }}>
      {profile.notFound ? (
        <Stack.Screen name="ProfileSetup" component={ProfileSetupScreen} options={{ headerShown: false }} />
      ) : (
        <>
          <Stack.Screen name="MainTabs" component={MainTabs} options={{ headerShown: false }} />
          <Stack.Screen name="Results" component={ResultsScreen} options={{ title: 'Results' }} />
          <Stack.Screen name="Product" component={ProductScreen} options={{ title: 'Product' }} />
          <Stack.Screen name="ProductEdit" component={ProductEditScreen} options={{ title: 'Product' }} />
          <Stack.Screen name="Routine" component={RoutineScreen} options={{ title: 'Routine' }} />
          <Stack.Screen name="ScheduleRule" component={ScheduleRuleScreen} options={{ title: 'Schedule' }} />
        </>
      )}
    </Stack.Navigator>
  );
}

function Root() {
  const { status } = useAuth();
  if (status === 'loading') return <Splash />;
  if (status === 'signedIn') return <SignedIn />;
  return (
    <Stack.Navigator>
      <Stack.Screen name="Welcome" component={WelcomeScreen} options={{ headerShown: false }} />
    </Stack.Navigator>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <AuthProvider>
        <NavigationContainer theme={navigationTheme}>
          <Root />
        </NavigationContainer>
      </AuthProvider>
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
    backgroundColor: colors.background,
  },
  brand: { fontSize: 34, fontWeight: '800', color: colors.primary },
});
