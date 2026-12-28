// The tab bar: Today, Shelf, Routines and You, with a raised Scan button in the middle.
// Scanning is an action, not a place, so the button opens the scan sheet instead of
// switching to a tab (DECISION_LOG.md D-047).

import type { BottomTabBarProps } from '@react-navigation/bottom-tabs';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import Icon, { type IconName } from '../components/Icon';
import { Txt } from '../components/ui';
import { colors, shadow, space, touch } from '../theme';

const TABS: Record<string, { label: string; icon: IconName }> = {
  Today: { label: 'Today', icon: 'home' },
  Shelf: { label: 'Shelf', icon: 'shelf' },
  Routines: { label: 'Routines', icon: 'routine' },
  You: { label: 'You', icon: 'me' },
};

export default function TabBar({ state, navigation }: BottomTabBarProps) {
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.bar, { paddingBottom: Math.max(insets.bottom, space.xs) }]} accessibilityRole="tablist">
      {state.routes.map((route, index) => {
        if (route.name === 'ScanTab') {
          return (
            <View key={route.key} style={styles.tab}>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Scan a label"
                testID="tab-scan"
                onPress={() => navigation.navigate('ScanSheet')}
                style={({ pressed }) => [styles.scanButton, pressed && styles.pressed]}
              >
                <Icon name="scan" size={26} color={colors.onPrimary} />
              </Pressable>
            </View>
          );
        }
        const tab = TABS[route.name];
        const focused = state.index === index;
        const color = focused ? colors.primary : colors.textSubtle;
        return (
          <Pressable
            key={route.key}
            accessibilityRole="tab"
            accessibilityState={{ selected: focused }}
            accessibilityLabel={tab.label}
            testID={`tab-${route.name.toLowerCase()}`}
            onPress={() => {
              const event = navigation.emit({ type: 'tabPress', target: route.key, canPreventDefault: true });
              if (!focused && !event.defaultPrevented) navigation.navigate(route.name);
            }}
            style={styles.tab}
          >
            <Icon name={tab.icon} size={26} color={color} />
            <Txt variant="caption" color={color}>
              {tab.label}
            </Txt>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    justifyContent: 'space-around',
    alignItems: 'flex-start',
    backgroundColor: colors.bg,
    borderTopWidth: 1,
    borderTopColor: colors.lineTabBar,
    paddingTop: space.xs,
    paddingHorizontal: space.xxs,
  },
  tab: { flex: 1, minHeight: touch.min, alignItems: 'center', gap: 3 },
  scanButton: {
    width: 60,
    height: 60,
    borderRadius: 30,
    marginTop: -26,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
    ...shadow.scan,
  },
  pressed: { opacity: 0.8 },
});
