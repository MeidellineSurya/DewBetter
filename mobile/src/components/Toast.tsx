// A short message floating above the tab bar, e.g. after saving a product: what happened, what
// it means, and one action. Announced to screen readers, and it goes away on its own.

import { useEffect } from 'react';
import { AccessibilityInfo, Pressable, StyleSheet, View } from 'react-native';

import { colors, radius, shadow, space, touch } from '../theme';
import Icon, { type IconName } from './Icon';
import { Txt } from './ui';

const SHOW_FOR_MS = 7000;

export default function Toast({
  icon,
  title,
  subtitle,
  actionLabel,
  onAction,
  onDismiss,
}: {
  icon: IconName;
  title: string;
  subtitle?: string;
  actionLabel?: string;
  onAction?: () => void;
  onDismiss: () => void;
}) {
  useEffect(() => {
    AccessibilityInfo.announceForAccessibility([title, subtitle].filter(Boolean).join('. '));
    const timer = setTimeout(onDismiss, SHOW_FOR_MS);
    return () => clearTimeout(timer);
  }, [title, subtitle, onDismiss]);

  return (
    <View style={styles.toast} accessibilityRole="alert" testID="toast">
      <View style={styles.disc}>
        <Icon name={icon} color={colors.text} />
      </View>
      <View style={styles.text}>
        <Txt variant="headline" color={colors.onPrimary} style={styles.title}>
          {title}
        </Txt>
        {subtitle ? (
          <Txt variant="footnote" color={colors.toastMuted}>
            {subtitle}
          </Txt>
        ) : null}
      </View>
      {actionLabel && onAction ? (
        <Pressable accessibilityRole="button" onPress={onAction} style={styles.action}>
          <Txt variant="callout" color={colors.toastAction}>
            {actionLabel}
          </Txt>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  toast: {
    position: 'absolute',
    left: space.sm,
    right: space.sm,
    bottom: space.sm,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    backgroundColor: colors.toast,
    borderRadius: radius.lg,
    paddingVertical: space.sm,
    paddingHorizontal: 14,
    ...shadow.raised,
  },
  disc: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: colors.clashSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  text: { flex: 1, gap: 2 },
  title: { fontSize: 14.5 },
  action: { minHeight: touch.min, justifyContent: 'center', paddingHorizontal: space.xxs },
});
