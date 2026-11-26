// The Shelf tab: your products as cards, with filters. A product just saved from a scan gets a
// soft ring and a toast that says what it clashes with, naming the other product.

import { useFocusEffect } from '@react-navigation/native';
import { useCallback, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import Icon from '../components/Icon';
import OfflineNotice, { FreshnessPill } from '../components/OfflineNotice';
import ProductCard, { AddProductCard } from '../components/ProductCard';
import Toast from '../components/Toast';
import { Button, Chip, EmptyState, Heading, Muted, Screen } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { interactionLabel } from '../lib/labels';
import { takeSavedProduct } from '../lib/pendingIntent';
import { clashCounts, filterShelf, routinesByProduct, type ShelfFilter } from '../lib/shelf';
import type { MainTabScreenProps } from '../navigation/types';
import { colors, space } from '../theme';

type SavedToast = { productId: string; name: string; clash: string | null };

export default function ShelfScreen({ navigation }: MainTabScreenProps<'Shelf'>) {
  const products = useCachedResource('products', api.listProducts);
  const conflicts = useCachedResource('conflicts', api.listConflicts);
  const routines = useCachedResource('routines', api.listRoutines);
  const [filter, setFilter] = useState<ShelfFilter>('all');
  const [toast, setToast] = useState<SavedToast | null>(null);
  const [savedId, setSavedId] = useState<string | null>(null);

  // A product was just saved from a scan: ring it, and say what it clashes with. Its analysis
  // compares it with the rest of the shelf. (The tabs can lose and regain focus while the save
  // sheet closes, so the answer isn't tied to this one focus.)
  useFocusEffect(
    useCallback(() => {
      const justSaved = takeSavedProduct();
      if (!justSaved) return;
      setSavedId(justSaved);
      Promise.all([api.getProductAnalysis(justSaved), api.getProduct(justSaved)])
        .then(([analysis, product]) => {
          const clash = analysis.interactions.find((interaction) => interaction.other_product);
          setToast({
            productId: justSaved,
            name: product.name,
            clash: clash
              ? `New clash: ${interactionLabel(clash.kind).toLowerCase()} as ${clash.other_product!.name}`
              : null,
          });
        })
        .catch(() => {}); // the ring still shows which card is new
    }, []),
  );

  const dismissToast = useCallback(() => setToast(null), []);

  const all = products.data ?? [];
  const clashes = clashCounts(conflicts.data ?? []);
  const memberships = routinesByProduct(routines.data ?? []);
  const shown = filterShelf(all, filter, clashes, memberships);
  const withClash = all.filter((product) => (clashes.get(product.id) ?? 0) > 0).length;
  const openScan = () => navigation.navigate('ScanSheet');

  const filters: { value: ShelfFilter; label: string }[] = [
    { value: 'all', label: 'All' },
    { value: 'clash', label: `Has a clash · ${withClash}` },
    { value: 'inRoutine', label: 'In a routine' },
    { value: 'notInRoutine', label: 'Not in one' },
  ];

  // Cards two to a row.
  const cells = [...shown.map((product) => ({ product })), { product: null }];
  const rows: (typeof cells)[] = [];
  for (let i = 0; i < cells.length; i += 2) rows.push(cells.slice(i, i + 2));

  return (
    <View style={styles.flex}>
      <Screen onRefresh={() => Promise.all([products.refresh(), conflicts.refresh(), routines.refresh()])} testID="shelf">
        <OfflineNotice offline={products.offline} savedAt={products.savedAt} />
        <View style={styles.header}>
          <Heading>Shelf</Heading>
          {products.offline ? (
            <FreshnessPill offline={products.offline} savedAt={products.savedAt} />
          ) : (
            <Muted>{all.length === 1 ? '1 product' : `${all.length} products`}</Muted>
          )}
        </View>

        {products.data && all.length === 0 ? (
          <EmptyState
            art={
              <View style={styles.drops}>
                <Icon name="drop" color={colors.primary} />
                <Icon name="drop" color={colors.primary} />
                <Icon name="drop" color={colors.primary} />
              </View>
            }
            title="Your shelf is empty"
            body="Scan a label and save it. We’ll check every new product against the rest."
            action={<Button title="Scan a label" icon="scan" onPress={openScan} />}
          />
        ) : (
          <>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.filters} style={styles.filterRow}>
              {filters.map((option) => (
                <Chip
                  key={option.value}
                  variant="filter"
                  role="radio"
                  label={option.label}
                  icon={option.value === 'clash' ? 'clash' : undefined}
                  selected={filter === option.value}
                  onPress={() => setFilter(option.value)}
                />
              ))}
            </ScrollView>
            {rows.map((row, index) => (
              <View key={index} style={styles.gridRow}>
                {row.map(({ product }) =>
                  product ? (
                    <ProductCard
                      key={product.id}
                      name={product.name}
                      subtitle={[
                        `${product.ingredients.length} ingredients`,
                        ...(memberships.get(product.id) ?? []).map((m) => m.routine.name),
                      ].join(' · ')}
                      clashes={clashes.get(product.id) ?? 0}
                      isNew={product.id === savedId}
                      onPress={() => navigation.navigate('Product', { productId: product.id })}
                    />
                  ) : (
                    <AddProductCard key="add" onPress={openScan} />
                  ),
                )}
                {row.length === 1 ? <View style={styles.flex} /> : null}
              </View>
            ))}
          </>
        )}
      </Screen>
      {toast ? (
        <Toast
          icon="clash"
          title={`${toast.name} is on your shelf`}
          subtitle={toast.clash ?? 'No clashes with your other products.'}
          actionLabel="View"
          onAction={() => {
            const productId = toast.productId;
            dismissToast();
            navigation.navigate('Product', { productId });
          }}
          onDismiss={dismissToast}
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  drops: { flexDirection: 'row', gap: 6, alignItems: 'flex-end' },
  filterRow: { marginHorizontal: -space.gutter },
  filters: { gap: 6, paddingHorizontal: space.gutter },
  gridRow: { flexDirection: 'row', gap: 10 },
});
