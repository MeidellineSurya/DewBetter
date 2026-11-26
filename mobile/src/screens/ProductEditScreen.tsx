// Edit a product, or add one by hand. Saving matches the list to the ingredient database again
// and recomputes the never-together marks.

import { useEffect, useState } from 'react';

import * as api from '../api/endpoints';
import { Button, ErrorText, Heading, Muted, Screen, TextField, TopBar } from '../components/ui';
import { parseTypedIngredients } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';

export default function ProductEditScreen({ route, navigation }: RootStackScreenProps<'ProductEdit'>) {
  const { productId } = route.params;
  const [name, setName] = useState('');
  const [brand, setBrand] = useState('');
  const [ingredients, setIngredients] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!productId) return;
    api
      .getProduct(productId)
      .then((product) => {
        setName(product.name);
        setBrand(product.brand ?? '');
        setIngredients(product.ingredients.map((line) => line.name).join('\n'));
      })
      .catch((caught) => setError(caught instanceof Error ? caught.message : String(caught)));
  }, [productId]);

  async function save() {
    setError('');
    setSaving(true);
    const fields = {
      name: name.trim(),
      brand: brand.trim() || null,
      ingredients: parseTypedIngredients(ingredients),
    };
    try {
      const saved = productId ? await api.updateProduct(productId, fields) : await api.createProduct(fields);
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
      <TopBar onBack={() => navigation.goBack()} />
      <Heading>{productId ? 'Edit product' : 'New product'}</Heading>
      <TextField label="Name" testID="product-name" value={name} onChangeText={setName} placeholder="e.g. Night serum" />
      <TextField label="Brand" hint="(optional)" value={brand} onChangeText={setBrand} />
      <TextField
        label="Ingredients"
        testID="product-ingredients"
        value={ingredients}
        onChangeText={setIngredients}
        multiline
        help="One per line, in label order. Commas also work."
      />
      <Muted>Ingredients are matched to the ingredient database when you save. Check any a scan misread.</Muted>
      <ErrorText>{error}</ErrorText>
      <Button title={productId ? 'Save changes' : 'Save to shelf'} testID="product-save" onPress={save} loading={saving} disabled={!name.trim()} />
    </Screen>
  );
}
