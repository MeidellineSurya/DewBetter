// The dew reader: a breathing drop with two ripples, shown while a label is read. It says
// "working" without pretending to know how far along it is, because the API sends one answer
// at the end. With Reduce Motion on, the drop stays still.

import { useEffect, useState } from 'react';
import { AccessibilityInfo, Animated, Easing, StyleSheet, View } from 'react-native';
import Svg, { Ellipse, Path } from 'react-native-svg';

import { colors, motion } from '../theme';

export function useReduceMotion(): boolean {
  const [reduce, setReduce] = useState(false);
  useEffect(() => {
    AccessibilityInfo.isReduceMotionEnabled().then(setReduce);
    const subscription = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduce);
    return () => subscription.remove();
  }, []);
  return reduce;
}

/** 0 → 1 → 0 and repeat: the drop breathing in and out. */
function breathe(value: Animated.Value) {
  const half = { duration: motion.loop / 2, easing: Easing.inOut(Easing.ease), useNativeDriver: true };
  return Animated.loop(
    Animated.sequence([
      Animated.timing(value, { toValue: 1, ...half }),
      Animated.timing(value, { toValue: 0, ...half }),
    ]),
  );
}

/** 0 → 1, jump back, repeat: one ripple spreading out and fading. */
function spread(value: Animated.Value) {
  return Animated.loop(
    Animated.timing(value, { toValue: 1, duration: motion.loop, easing: Easing.out(Easing.ease), useNativeDriver: true }),
  );
}

export default function DewLoader({ size = 180 }: { size?: number }) {
  const reduce = useReduceMotion();
  // Made once and kept for the component's life.
  const [breath] = useState(() => new Animated.Value(0));
  const [rippleA] = useState(() => new Animated.Value(0));
  const [rippleB] = useState(() => new Animated.Value(0));

  useEffect(() => {
    if (reduce) return;
    const animations = [breathe(breath), spread(rippleA)];
    animations.forEach((animation) => animation.start());
    // The second ripple starts half a cycle later, so one is always spreading.
    const second = spread(rippleB);
    const timer = setTimeout(() => second.start(), motion.loop / 2);
    return () => {
      clearTimeout(timer);
      [...animations, second].forEach((animation) => animation.stop());
    };
  }, [reduce, breath, rippleA, rippleB]);

  const ringStyle = (value: Animated.Value) => ({
    transform: [{ scale: value.interpolate({ inputRange: [0, 1], outputRange: [0.6, 1.6] }) }],
    opacity: value.interpolate({ inputRange: [0, 1], outputRange: [0.7, 0] }),
  });

  return (
    <View
      style={[styles.box, { width: size, height: size }]}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {reduce ? null : (
        <>
          <Animated.View style={[styles.ring, ringStyle(rippleA)]} />
          <Animated.View style={[styles.ring, ringStyle(rippleB)]} />
        </>
      )}
      <Animated.View
        style={{ transform: [{ scale: breath.interpolate({ inputRange: [0, 1], outputRange: [1, 1.07] }) }] }}
      >
        <Svg width={84} height={84} viewBox="0 0 24 24">
          <Path d="M12 3c3.5 4.2 6 7.5 6 10.5a6 6 0 0 1-12 0C6 10.5 8.5 7.2 12 3z" fill={colors.bg} />
          <Ellipse cx={10} cy={11.5} rx={1.1} ry={2} fill={colors.surface} />
        </Svg>
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { alignItems: 'center', justifyContent: 'center' },
  ring: {
    position: 'absolute',
    top: 20,
    left: 20,
    right: 20,
    bottom: 20,
    borderRadius: 999,
    borderWidth: 1.5,
    borderColor: colors.dew,
  },
});
