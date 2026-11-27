// One product. Its never-together marks come first, because they change how it's used; then
// its flags for this profile, then the ingredient list on demand.

import { useState } from 'react';
import { Alert, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { ProductOut } from '../api/types';
import { FlagCard, ProductClashCard } from '../components/flags';
import IngredientRow from '../components/IngredientRow';
import { SwatchHeader, swatchText } from '../components/LabelSwatch';
import OfflineNotice from '../components/OfflineNotice';
import {
  Banner,
  Button,
  Card,
  Chip,
  ChipRow,
  ErrorText,
  Heading,
  IconButton,
  LinkButton,
  Muted,
  Screen,
  SectionTitle,
  Skeleton,
  TopBar,
} from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { scheduleLabel } from '../lib/labels';
import { flagsFor, NO_DECISIONS, entryState } from '../lib/results';
import { otherProduct, routinesByProduct } from '../lib/shelf';
import type { RootStackScreenProps } from '../navigation/types';
import { invalidate } from '../storage/cache';
import { space } from '../theme';

export default function ProductScreen({ route, navigation }: RootStackScreenProps<'Product'>) {
  const { productId } = route.params;
  const product = useCachedResource(`product:${productId}`, () => api.getProduct(productId));
  const analysis = useCachedResource(`product-analysis:${productId}`, () => api.getProductAnalysis(productId));
  const conflicts = useCachedResource('conflicts', api.listConflicts);
  const routines = useCachedResource('routines', api.listRoutines);
  const [choosingRoutine, setChoosingRoutine] = useState(false);
  const [showList, setShowList] = useState(false);
  const [error, setError] = useState('');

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

  function addToRoutine() {
    const all = routines.data ?? [];
    if (all.length === 0) navigation.navigate('NewRoutine', { productId });
    else if (all.length === 1) navigation.navigate('ScheduleRule', { routineId: all[0].id, productId });
    else setChoosingRoutine(!choosingRoutine);
  }

  const back = <IconButton icon="back" label="Back" disc onPress={() => navigation.goBack()} testID="product-back" />;

  if (product.notFound) {
    return (
      <Screen>
        <TopBar onBack={() => navigation.goBack()} />
        <Banner tone="info">This product no longer exists.</Banner>
      </Screen>
    );
  }

  const data = product.data;
  if (!data) {
    return (
      <Screen edges={[]} header={<SwatchHeader text="" left={back} />}>
        <OfflineNotice offline={product.offline} savedAt={product.savedAt} />
        <Skeleton height={32} width="60%" />
        <Skeleton height={50} round />
        <Skeleton height={120} />
      </Screen>
    );
  }

  const marks = (conflicts.data ?? []).filter((conflict) => conflict.products.some((p) => p.id === productId));
  const memberships = routinesByProduct(routines.data ?? []).get(productId) ?? [];
  const names = data.ingredients.map((line) => line.name);
  const subtitle = [
    data.brand ?? 'No brand',
    `${data.ingredients.length} ingredients`,
    memberships.length ? null : 'not in a routine',
  ]
    .filter(Boolean)
    .join(' · ');
  const flags = analysis.data?.flags ?? [];

  // A recognised ingredient opens its detail. (A spelling guess is fixed by editing the list.)
  function openerFor(line: ProductOut['ingredients'][number]) {
    if (!line.match || line.match.method === 'fuzzy') return undefined;
    const match = line.match;
    return () =>
      navigation.navigate('Ingredient', {
        ingredientId: match.ingredient_id,
        name: line.name,
        position: line.position,
        total: data!.ingredients.length,
        context: data!.name,
      });
  }

  return (
    <Screen
      edges={[]}
      onRefresh={() => Promise.all([product.refresh(), analysis.refresh(), conflicts.refresh(), routines.refresh()])}
      header={
        <SwatchHeader
          text={swatchText(names)}
          height={170}
          left={back}
          right={
            <IconButton
              icon="edit"
              label="Edit product"
              disc
              onPress={() => navigation.navigate('ProductEdit', { productId })}
            />
          }
        />
      }
      contentStyle={styles.content}
      testID="product"
    >
      <OfflineNotice offline={product.offline} savedAt={product.savedAt} />
      <View style={styles.titleBlock}>
        <Heading>{data.name}</Heading>
        <Muted>{subtitle}</Muted>
        {memberships.map(({ routine, rule }) => (
          <Muted key={routine.id}>{`${routine.name} · ${scheduleLabel(rule.time_of_day, rule.frequency)}`}</Muted>
        ))}
      </View>

      <Button title="Add to a routine" icon="plus" onPress={addToRoutine} testID="product-add-to-routine" />
      {choosingRoutine ? (
        <Card>
          <Muted>Which routine?</Muted>
          <ChipRow>
            {(routines.data ?? []).map((routine) => (
              <Chip
                key={routine.id}
                label={routine.name}
                role="radio"
                selected={memberships.some((m) => m.routine.id === routine.id)}
                onPress={() => navigation.navigate('ScheduleRule', { routineId: routine.id, productId })}
              />
            ))}
          </ChipRow>
          <LinkButton title="New routine" icon="plus" onPress={() => navigation.navigate('NewRoutine', { productId })} />
        </Card>
      ) : null}

      <SectionTitle>{marks.length > 1 ? `Never together · ${marks.length}` : 'Never together'}</SectionTitle>
      {marks.length === 0 ? <Muted>No clashes with your other products.</Muted> : null}
      {marks.map((mark) => (
        <ProductClashCard
          key={mark.id}
          kind={mark.kind}
          otherProduct={otherProduct(mark, productId)?.name ?? 'another product'}
          ingredients={mark.ingredients ?? []}
          reason={mark.reason}
          interpretation={mark.interpretation}
          citation={mark.source_citation}
        />
      ))}

      <SectionTitle>For your profile</SectionTitle>
      {analysis.data && flags.length === 0 ? <Muted>Nothing to flag for your profile.</Muted> : null}
      {flags.map((flag) => (
        <FlagCard
          key={`${flag.code}-${flag.title}`}
          flag={flag}
          onIngredient={(name) => {
            const line = data.ingredients.find((l) => l.name === name);
            return line ? openerFor(line) : undefined;
          }}
        />
      ))}

      <LinkButton
        title={showList ? 'Hide the ingredients' : `See all ${data.ingredients.length} ingredients`}
        onPress={() => setShowList(!showList)}
        testID="product-show-ingredients"
      />
      {showList ? (
        <View style={styles.list}>
          {data.ingredients.map((line) => {
            const entry = { position: line.position, name: line.name, match: line.match };
            return (
              <IngredientRow
                key={line.position}
                entry={entry}
                state={entryState(entry, NO_DECISIONS)}
                flags={flagsFor(line.name, flags)}
                onOpen={openerFor(line)}
              />
            );
          })}
        </View>
      ) : null}

      <ErrorText>{error}</ErrorText>
      <View style={styles.actions}>
        <Button
          title="Edit"
          icon="edit"
          variant="secondary"
          style={styles.flex}
          onPress={() => navigation.navigate('ProductEdit', { productId })}
        />
        <Button title="Delete" icon="trash" variant="danger" style={styles.flex} onPress={confirmDelete} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { paddingTop: space.md },
  titleBlock: { gap: space.xxs },
  list: { gap: space.xxs },
  actions: { flexDirection: 'row', gap: space.xs, marginTop: space.xs },
  flex: { flex: 1 },
});
