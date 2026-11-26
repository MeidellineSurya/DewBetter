// Save a scan to the shelf. A scan doesn't know the product's name, so we ask. Then a last look
// at the list: unrecognised text stays unless the person removes it (one tap each), because we
// can't be sure it isn't a real ingredient.

import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import Icon from '../components/Icon';
import LabelSwatch from '../components/LabelSwatch';
import {
  Button,
  ErrorText,
  Heading,
  IconButton,
  LinkButton,
  Muted,
  Screen,
  SectionTitle,
  TextField,
  Txt,
} from '../components/ui';
import { parseTypedIngredients } from '../lib/labels';
import { rememberSavedProduct } from '../lib/pendingIntent';
import type { RootStackScreenProps, SaveLine } from '../navigation/types';
import { invalidate } from '../storage/cache';
import { colors, fonts, radius, space } from '../theme';

/** The list as one line of text: confirmed guesses marked, unrecognised text dotted. */
function QuickCheck({ lines }: { lines: SaveLine[] }) {
  return (
    <Txt variant="footnote" style={styles.quickCheck}>
      {lines.map((line, index) => (
        <Txt key={`${line.name}-${index}`} variant="footnote" style={styles.quickCheckText}>
          <Txt
            variant="footnote"
            style={[
              styles.quickCheckText,
              line.state === 'confirmed' && styles.confirmed,
              line.state === 'none' && styles.unrecognised,
            ]}
          >
            {line.state === 'confirmed' ? `${line.name} ✓` : line.name}
          </Txt>
          {index < lines.length - 1 ? ' · ' : ''}
        </Txt>
      ))}
    </Txt>
  );
}

export default function SaveProductScreen({ route, navigation }: RootStackScreenProps<'SaveProduct'>) {
  const [lines, setLines] = useState<SaveLine[]>(route.params.lines);
  const [name, setName] = useState('');
  const [brand, setBrand] = useState('');
  const [editing, setEditing] = useState(false);
  const [listText, setListText] = useState(route.params.lines.map((line) => line.name).join('\n'));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const unrecognised = lines.filter((line) => line.state === 'none');

  async function save() {
    setError('');
    setSaving(true);
    try {
      const ingredients = editing ? parseTypedIngredients(listText) : lines.map((line) => line.name);
      const saved = await api.createProduct({ name: name.trim(), brand: brand.trim() || null, ingredients });
      // Saving recomputes this user's never-together marks on the server.
      invalidate('products', 'conflicts', 'routines', 'product:', 'product-analysis:');
      // Back down to the tabs, closing this sheet and the results. The Shelf then rings the new
      // card and says what it clashes with.
      rememberSavedProduct(saved.id);
      navigation.popTo('MainTabs', { screen: 'Shelf' });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <Screen edges={['top', 'bottom']} testID="save-product">
      <View style={styles.header}>
        <Heading size="title">Save to your shelf</Heading>
        <IconButton icon="close" label="Close" onPress={() => navigation.goBack()} />
      </View>
      <View style={styles.picture}>
        <LabelSwatch text={route.params.swatch} height={88} fontSize={6} paddingTop={8} borderRadius={radius.md} style={styles.swatch} />
        <View style={styles.flex}>
          <Txt variant="headline">The label, as read</Txt>
          <Muted>Products have no packshots here. Your shelf shows each one as a tile with its initial.</Muted>
        </View>
      </View>
      <TextField label="Name" testID="product-name" value={name} onChangeText={setName} placeholder="e.g. AHA toner" />
      <TextField
        label="Brand"
        hint="(optional)"
        value={brand}
        onChangeText={setBrand}
        placeholder="e.g. the brand on the bottle"
      />
      <View style={styles.listHeader}>
        <SectionTitle>Ingredient list · quick check</SectionTitle>
        <LinkButton title={editing ? 'Done' : 'Edit'} onPress={() => setEditing(!editing)} />
      </View>
      {editing ? (
        <TextField
          label="Ingredients"
          value={listText}
          onChangeText={setListText}
          multiline
          help="One per line, in label order. Commas also work."
        />
      ) : (
        <>
          <View style={styles.listBox}>
            <QuickCheck lines={lines} />
          </View>
          {unrecognised.map((line) => (
            <View key={line.name} style={styles.unrecognisedNote}>
              <Icon name="unknown" size={15} color={colors.textMuted} />
              <Muted style={styles.flex}>{`“${line.name}” wasn’t recognised. Remove it if it isn’t an ingredient.`}</Muted>
              <LinkButton
                title="Remove"
                testID={`remove-${line.name}`}
                onPress={() => {
                  const kept = lines.filter((other) => other !== line);
                  setLines(kept);
                  setListText(kept.map((other) => other.name).join('\n'));
                }}
              />
            </View>
          ))}
        </>
      )}
      <ErrorText>{error}</ErrorText>
      <Button title="Save to shelf" testID="product-save" onPress={save} loading={saving} disabled={!name.trim()} />
      <Muted style={styles.center}>We’ll check it against your other products.</Muted>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginTop: space.xs },
  picture: { flexDirection: 'row', gap: space.sm, alignItems: 'center' },
  swatch: { width: 72, paddingHorizontal: 8 },
  listHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  listBox: {
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    paddingVertical: 10,
    paddingHorizontal: space.sm,
  },
  quickCheck: { lineHeight: 22 },
  quickCheckText: { fontSize: 13.5, color: colors.text },
  confirmed: { color: colors.primary, fontFamily: fonts.semibold },
  unrecognised: { color: colors.textMuted, textDecorationLine: 'underline', textDecorationStyle: 'dotted' },
  unrecognisedNote: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.xs,
    paddingVertical: space.xxs,
    paddingHorizontal: 10,
    borderRadius: radius.sm,
    backgroundColor: colors.sand,
  },
  flex: { flex: 1 },
  center: { textAlign: 'center' },
});
