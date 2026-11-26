// One product: its analysis, its never-together marks, and adding it to a routine.

import { useState } from 'react';
import { Alert, StyleSheet, Text } from 'react-native';

import * as api from '../api/endpoints';
import AnalysisView from '../components/AnalysisView';
import OfflineNotice from '../components/OfflineNotice';
import {
  Banner,
  Button,
  Card,
  Chip,
  ChipRow,
  ErrorText,
  Heading,
  Muted,
  Pill,
  Screen,
  SectionTitle,
} from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { interactionLabel } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';
import { colors, type } from '../theme';

export default function ProductScreen({ route, navigation }: RootStackScreenProps<'Product'>) {
  const { productId } = route.params;
  const product = useCachedResource(`product:${productId}`, () => api.getProduct(productId));
  const analysis = useCachedResource(`product-analysis:${productId}`, () =>
    api.getProductAnalysis(productId),
  );
  const conflicts = useCachedResource('conflicts', api.listConflicts);
  const routines = useCachedResource('routines', api.listRoutines);
  const [error, setError] = useState('');

  const marks = conflicts.data?.filter((c) => c.products.some((p) => p.id === productId)) ?? [];

  function confirmDelete() {
    Alert.alert('Delete this product?', 'It is also removed from your routines.', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Delete',
        style: 'destructive',
        onPress: async () => {
          try {
            await api.deleteProduct(productId);
            invalidate('products', 'conflicts', 'routines', 'product-analysis:');
            navigation.goBack();
          } catch (caught) {
            setError(caught instanceof Error ? caught.message : 'Could not delete.');
          }
        },
      },
    ]);
  }

  function refreshAll() {
    return Promise.all([product.refresh(), analysis.refresh(), conflicts.refresh()]);
  }

  if (product.notFound) {
    return (
      <Screen>
        <Banner tone="warning">This product no longer exists.</Banner>
      </Screen>
    );
  }

  return (
    <Screen onRefresh={refreshAll}>
      <OfflineNotice offline={product.offline} savedAt={product.savedAt} />
      {product.data ? (
        <>
          <Heading>{product.data.name}</Heading>
          {product.data.brand ? <Muted>{product.data.brand}</Muted> : null}
          <Button
            title="Edit"
            variant="secondary"
            onPress={() => navigation.navigate('ProductEdit', { productId })}
          />
        </>
      ) : (
        <Muted>Loading…</Muted>
      )}

      <SectionTitle>Never together</SectionTitle>
      {marks.length === 0 ? <Muted>No clashes with your other products.</Muted> : null}
      {marks.map((mark) => {
        const other = mark.products.find((p) => p.id !== productId);
        return (
          <Card key={mark.id}>
            <Pill tone="caution">{interactionLabel(mark.kind)}</Pill>
            <Text style={styles.title}>With {other?.name}</Text>
            {mark.ingredients ? <Muted>{mark.ingredients.join(' + ')}</Muted> : null}
            {mark.reason ? <Text style={styles.body}>{mark.reason}</Text> : null}
            {mark.source === 'user' ? <Muted>You marked these yourself.</Muted> : null}
          </Card>
        );
      })}

      <SectionTitle>Add to a routine</SectionTitle>
      {routines.data?.length === 0 ? <Muted>Create a routine on the Routines tab first.</Muted> : null}
      <ChipRow>
        {routines.data?.map((routine) => (
          <Chip
            key={routine.id}
            label={routine.name}
            selected={routine.rules.some((rule) => rule.product_id === productId)}
            onPress={() => navigation.navigate('ScheduleRule', { routineId: routine.id, productId })}
          />
        ))}
      </ChipRow>

      {analysis.data ? <AnalysisView analysis={analysis.data} /> : null}

      <ErrorText>{error}</ErrorText>
      <Button title="Delete product" variant="danger" onPress={confirmDelete} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  title: { fontSize: type.title, fontWeight: '600', color: colors.text },
  body: { fontSize: type.body, color: colors.text, lineHeight: 21 },
});
