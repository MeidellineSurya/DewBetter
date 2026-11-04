// Shared placeholder layout for screens that aren't built yet.
// The badge says which phase replaces the screen, so nothing looks more finished than it is.

import type { ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';

type Props = {
  title: string;
  builtIn: string;
  description: string;
  children?: ReactNode;
};

export default function StubScreen({ title, builtIn, description, children }: Props) {
  return (
    <View style={styles.container}>
      <Text style={styles.badge}>STUB · built in {builtIn}</Text>
      <Text style={styles.title}>{title}</Text>
      <Text style={styles.description}>{description}</Text>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    padding: 24,
    gap: 12,
    backgroundColor: '#fff',
  },
  badge: {
    alignSelf: 'flex-start',
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 4,
    backgroundColor: '#fff3cd',
    color: '#664d03',
    fontSize: 12,
    fontWeight: '600',
  },
  title: {
    fontSize: 24,
    fontWeight: '700',
  },
  description: {
    fontSize: 16,
    color: '#444',
    lineHeight: 22,
  },
});
