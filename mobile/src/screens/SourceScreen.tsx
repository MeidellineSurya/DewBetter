// The source sheet, from any source chip: the full title, the link, and the reminder that
// flags are information, not medical advice. Said here, once, instead of on every card.

import { Linking, StyleSheet, View } from 'react-native';

import { Button, IconButton, Muted, Txt } from '../components/ui';
import { sourceChipLabel } from '../lib/sources';
import type { RootStackScreenProps } from '../navigation/types';
import { colors, radius, space } from '../theme';

export default function SourceScreen({ route, navigation }: RootStackScreenProps<'Source'>) {
  const { title, url } = route.params;
  return (
    <View style={styles.sheet} testID="source-sheet">
      <View style={styles.header}>
        <View style={styles.chip}>
          <Txt variant="inci">{sourceChipLabel(url)}</Txt>
        </View>
        <IconButton icon="close" label="Close" onPress={() => navigation.goBack()} />
      </View>
      <Txt variant="headline" style={styles.title}>
        {title}
      </Txt>
      <Txt variant="inci" color={colors.textMuted} selectable>
        {url}
      </Txt>
      <Button title="Open the source" onPress={() => Linking.openURL(url)} />
      <Muted>
        DewBetter explains ingredients using cited sources. It isn’t medical advice. If something worries you, a
        dermatologist can help.
      </Muted>
    </View>
  );
}

const styles = StyleSheet.create({
  sheet: { backgroundColor: colors.bg, padding: space.gutter, paddingBottom: space.xxxl, gap: space.sm },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  chip: {
    paddingHorizontal: 10,
    minHeight: 30,
    justifyContent: 'center',
    borderRadius: radius.xs,
    borderWidth: 1,
    borderColor: colors.lineChip,
    backgroundColor: colors.surface,
  },
  title: { fontSize: 17, lineHeight: 24 },
});
