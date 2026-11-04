// App entry point. Every screen and route is declared in this file (see DECISION_LOG.md D-008).
//
// Navigation structure:
//   Root stack
//   ├── Onboarding        first launch
//   ├── MainTabs          after onboarding
//   │   ├── Scan
//   │   ├── Routine
//   │   └── Calendar
//   └── Results           pushed on top of the tabs after a scan

import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { StatusBar } from 'expo-status-bar';

import type { MainTabParamList, RootStackParamList } from './src/navigation/types';
import CalendarScreen from './src/screens/CalendarScreen';
import OnboardingScreen from './src/screens/OnboardingScreen';
import ResultsScreen from './src/screens/ResultsScreen';
import RoutineScreen from './src/screens/RoutineScreen';
import ScanScreen from './src/screens/ScanScreen';

const Stack = createNativeStackNavigator<RootStackParamList>();
const Tab = createBottomTabNavigator<MainTabParamList>();

function MainTabs() {
  return (
    <Tab.Navigator>
      <Tab.Screen name="Scan" component={ScanScreen} />
      <Tab.Screen name="Routine" component={RoutineScreen} />
      <Tab.Screen name="Calendar" component={CalendarScreen} />
    </Tab.Navigator>
  );
}

export default function App() {
  return (
    <NavigationContainer>
      {/* Onboarding always shows first for now. Phase 8 remembers that it was completed. */}
      <Stack.Navigator initialRouteName="Onboarding">
        <Stack.Screen name="Onboarding" component={OnboardingScreen} options={{ title: 'Welcome' }} />
        <Stack.Screen name="MainTabs" component={MainTabs} options={{ headerShown: false }} />
        <Stack.Screen name="Results" component={ResultsScreen} options={{ title: 'Results' }} />
      </Stack.Navigator>
      <StatusBar style="auto" />
    </NavigationContainer>
  );
}
