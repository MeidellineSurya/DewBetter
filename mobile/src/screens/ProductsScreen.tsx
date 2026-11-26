// The Products tab: the user's products, each with how many never-together marks it has.

import { listConflicts, listProducts } from '../api/endpoints';
import OfflineNotice from '../components/OfflineNotice';
import { Button, Heading, ListRow, Muted, Pill, Screen } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import type { MainTabScreenProps } from '../navigation/types';

export default function ProductsScreen({ navigation }: MainTabScreenProps<'Products'>) {
  const products = useCachedResource('products', listProducts);
  const conflicts = useCachedResource('conflicts', listConflicts);

  function marksFor(productId: string): number {
    return conflicts.data?.filter((c) => c.products.some((p) => p.id === productId)).length ?? 0;
  }

  return (
    <Screen safeTop onRefresh={() => Promise.all([products.refresh(), conflicts.refresh()])}>
      <Heading>Products</Heading>
      <OfflineNotice offline={products.offline} savedAt={products.savedAt} />
      <Button title="Add a product" onPress={() => navigation.navigate('ProductEdit', {})} />
      {products.data?.length === 0 ? (
        <Muted>No products yet. Scan a label and save it, or add one by hand.</Muted>
      ) : null}
      {products.data?.map((product) => {
        const marks = marksFor(product.id);
        return (
          <ListRow
            key={product.id}
            title={product.name}
            subtitle={[product.brand, `${product.ingredients.length} ingredients`]
              .filter(Boolean)
              .join(' · ')}
            right={marks ? <Pill tone="caution">{`${marks} clash${marks > 1 ? 'es' : ''}`}</Pill> : null}
            onPress={() => navigation.navigate('Product', { productId: product.id })}
          />
        );
      })}
    </Screen>
  );
}
