// Create or edit a product. Opened from a scan, the ingredient list is filled in already.

import { useEffect, useState } from 'react';

import * as api from '../api/endpoints';
import { Button, ErrorText, Muted, Screen, TextField } from '../components/ui';
import { parseTypedIngredients } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';

export default function ProductEditScreen({ route, navigation }: RootStackScreenProps<'ProductEdit'>) {
  const { productId } = route.params;
  const [name, setName] = useState(route.params.name ?? '');
  const [brand, setBrand] = useState('');
  const [ingredients, setIngredients] = useState((route.params.ingredients ?? []).join('\n'));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    navigation.setOptions({ title: productId ? 'Edit product' : 'New product' });
    if (!productId) return;
    api
      .getProduct(productId)
      .then((product) => {
        setName(product.name);
        setBrand(product.brand ?? '');
        setIngredients(product.ingredients.map((line) => line.name).join('\n'));
      })
      .catch((caught) => setError(caught instanceof Error ? caught.message : String(caught)));
  }, [productId, navigation]);

  async function save() {
    setError('');
    setSaving(true);
    const fields = {
      name: name.trim(),
      brand: brand.trim() || null,
      ingredients: parseTypedIngredients(ingredients),
    };
    try {
      const saved = productId
        ? await api.updateProduct(productId, fields)
        : await api.createProduct(fields);
      // Saving recomputes this user's never-together marks on the server.
      invalidate('products', 'conflicts', 'routines', 'product:', 'product-analysis:');
      if (productId) navigation.goBack();
      else navigation.replace('Product', { productId: saved.id });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <Screen>
      <TextField label="Name" testID="product-name" value={name} onChangeText={setName} placeholder="e.g. Night serum" />
      <TextField label="Brand (optional)" value={brand} onChangeText={setBrand} />
      <TextField
        label="Ingredients"
        testID="product-ingredients"
        value={ingredients}
        onChangeText={setIngredients}
        multiline
        help="One per line, in label order. Commas also work."
      />
      <Muted>
        Ingredients are matched to the ingredient database when you save. Check any entries a scan
        misread.
      </Muted>
      <ErrorText>{error}</ErrorText>
      <Button title="Save" testID="product-save" onPress={save} loading={saving} disabled={!name.trim()} />
    </Screen>
  );
}
