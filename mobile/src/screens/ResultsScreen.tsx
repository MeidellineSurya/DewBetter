// One scan's results. Order: a summary strip, the flags for this profile by level, clashes with
// the shelf, then the full ingredient list on demand. Each layer answers the next question:
// what? why me? says who? what did you actually read? There is no score (DECISION_LOG.md D-048).

import { type ComponentRef, useRef, useState } from 'react';
import { type ScrollView, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { EntryOut, FlagSeverity, InteractionOut, RulesCheckedOut } from '../api/types';
import { ClashCard, FlagCard, levelOf } from '../components/flags';
import Icon from '../components/Icon';
import IngredientRow from '../components/IngredientRow';
import { SwatchHeader } from '../components/LabelSwatch';
import OfflineNotice from '../components/OfflineNotice';
import {
  Banner,
  Button,
  Card,
  Heading,
  IconButton,
  Muted,
  Pill,
  Screen,
  SectionTitle,
  Skeleton,
  Txt,
} from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { flagCountLabel, readingNote, SEVERITY_ORDER, shortDate, skinSummary } from '../lib/labels';
import {
  clashingProducts,
  countBySeverity,
  type Decisions,
  entryState,
  flagsFor,
  NO_DECISIONS,
  namesToSave,
  readingStats,
} from '../lib/results';
import type { RootStackScreenProps } from '../navigation/types';
import { colors, fonts, radius, shadow, space } from '../theme';

function Loading() {
  return (
    <View style={styles.loading} accessibilityLabel="Loading results" accessibilityState={{ busy: true }}>
      <Skeleton height={130} />
      {[0, 1, 2].map((key) => (
        <Card key={key} style={styles.loadingRow}>
          <Skeleton height={34} width={34} round />
          <View style={styles.flex}>
            <Skeleton height={10} width="30%" />
            <Skeleton height={14} width="80%" />
          </View>
        </Card>
      ))}
      <Muted style={styles.center}>Re-checking this scan for your current profile…</Muted>
    </View>
  );
}

/** The summary strip: counts per level, the clash by name, and how much was read. */
function Summary({
  counts,
  clashes,
  stats,
  when,
  rechecked,
  onShowList,
}: {
  counts: Record<FlagSeverity, number>;
  clashes: string[];
  stats: ReturnType<typeof readingStats>;
  when: string;
  rechecked: boolean;
  onShowList: () => void;
}) {
  return (
    <Card style={styles.summary}>
      <View style={styles.summaryTop}>
        <Heading>Your results</Heading>
        <Muted>{when}</Muted>
      </View>
      {rechecked ? (
        <Pill tone="ok" icon="refresh">
          Re-checked for your profile today
        </Pill>
      ) : null}
      <View style={styles.pills} accessibilityLabel="Summary">
        {SEVERITY_ORDER.filter((severity) => counts[severity] > 0).map((severity) => {
          const level = levelOf(severity);
          return (
            <Pill key={severity} tone={level.tone} icon={level.icon} size="lg">
              {flagCountLabel(severity, counts[severity])}
            </Pill>
          );
        })}
        {clashes.length ? (
          <Pill tone="clash" icon="clash" size="lg">
            {clashes.length === 1 ? `Clashes with ${clashes[0]}` : `Clashes with ${clashes.length} products`}
          </Pill>
        ) : null}
      </View>
      <Txt variant="footnote" color={colors.textMuted} onPress={onShowList} accessibilityRole="button">
        <Txt variant="footnote" style={styles.strong}>{`${stats.recognised} of ${stats.total}`}</Txt>
        {' recognised'}
        {stats.toConfirm ? (
          <Txt variant="footnote" color={colors.guess} style={styles.strong}>{` · ${stats.toConfirm} to confirm`}</Txt>
        ) : null}
        {stats.notRecognised ? ` · ${stats.notRecognised} not recognised` : ''}
      </Txt>
    </Card>
  );
}

/** Zero flags: reassuring but bounded. It never says "safe". */
function NothingToFlag({ stats, checked }: { stats: ReturnType<typeof readingStats>; checked: RulesCheckedOut }) {
  return (
    <Card style={[styles.summary, styles.nothing]}>
      <View style={styles.orb}>
        <Icon name="drop" color={colors.primary} />
      </View>
      <Heading>Nothing to flag for your profile</Heading>
      <Txt variant="body" color={colors.textOnTint}>
        None of these ingredients match your avoid list or our checks for your skin profile. That’s about our
        rules, not a verdict on the product.
      </Txt>
      <SectionTitle>What we checked</SectionTitle>
      <View style={styles.pills}>
        <Pill tone="ok" icon="check">
          Your avoid list
        </Pill>
        <Pill tone="ok" icon="check">
          {checked.skin_checks === 1 ? '1 skin check' : `${checked.skin_checks} skin checks`}
        </Pill>
        <Pill tone="ok" icon="check">
          {`${checked.pairing_rules} pairing rules · your shelf`}
        </Pill>
      </View>
      <Muted>
        <Txt variant="footnote" style={styles.strong}>{`${stats.recognised} of ${stats.total}`}</Txt> ingredients
        recognised
      </Muted>
    </Card>
  );
}

function clashKey(interaction: InteractionOut, index: number) {
  return `${interaction.other_product?.id ?? 'self'}-${interaction.ingredients.join('+')}-${index}`;
}

export default function ResultsScreen({ route, navigation }: RootStackScreenProps<'Results'>) {
  const { scanId, fresh = false } = route.params;
  const scan = useCachedResource(`scan:${scanId}`, () => api.getScan(scanId));
  const profile = useCachedResource('profile', api.getProfile);
  const products = useCachedResource('products', api.listProducts);
  const [decisions, setDecisions] = useState<Decisions>(NO_DECISIONS);
  const [showList, setShowList] = useState(false);
  const scrollRef = useRef<ComponentRef<typeof ScrollView>>(null);
  const listY = useRef(0);

  const data = scan.data;
  const close = (
    <IconButton
      icon={fresh ? 'close' : 'back'}
      label={fresh ? 'Close results' : 'Back'}
      disc
      onPress={() => navigation.goBack()}
      testID="results-close"
    />
  );

  if (!data) {
    return (
      <Screen edges={[]} header={<SwatchHeader text="" left={close} />}>
        {scan.notFound ? <Banner tone="info">This scan no longer exists.</Banner> : <Loading />}
        <OfflineNotice offline={scan.offline} savedAt={scan.savedAt} />
      </Screen>
    );
  }

  const { analysis } = data;
  const entries = analysis.ingredients;
  const stats = readingStats(entries, decisions);
  const counts = countBySeverity(analysis.flags);
  const withShelf = analysis.interactions.filter((interaction) => interaction.other_product);
  const inThisList = analysis.interactions.filter((interaction) => !interaction.other_product);
  const note = readingNote(data.cleanup_method);
  const skin = profile.data ? skinSummary(profile.data) : '';
  const otherProducts = (products.data ?? []).map((product) => product.name);

  // A recognised ingredient (or a guess the person confirmed) opens its detail.
  function openerFor(entry: EntryOut | undefined) {
    const state = entry ? entryState(entry, decisions) : 'none';
    if (!entry?.match || (state !== 'ok' && state !== 'confirmed')) return undefined;
    const match = entry.match;
    return () =>
      navigation.navigate('Ingredient', {
        ingredientId: match.ingredient_id,
        name: entry.name,
        position: entry.position,
        total: entries.length,
        context: 'This scan',
      });
  }

  function showIngredients() {
    setShowList(true);
    // Wait for the list to lay out, then bring it into view.
    setTimeout(() => scrollRef.current?.scrollTo({ y: listY.current - space.md, animated: true }), 60);
  }

  function save() {
    const names = namesToSave(entries, decisions);
    navigation.navigate('SaveProduct', {
      swatch: data!.raw_text,
      lines: entries.map((entry, index) => ({ name: names[index], state: entryState(entry, decisions) })),
    });
  }

  return (
    <Screen
      edges={[]}
      scrollRef={scrollRef}
      onRefresh={scan.refresh}
      header={<SwatchHeader text={data.raw_text} left={close} />}
      contentStyle={styles.content}
      testID="results"
      footer={
        entries.length ? (
          <>
            <Button
              title={showList ? 'Hide ingredients' : `All ${entries.length} ingredients`}
              variant="secondary"
              onPress={showList ? () => setShowList(false) : showIngredients}
              style={styles.flex}
              testID="results-all"
            />
            <Button title="Save as a product" icon="plus" onPress={save} style={styles.saveButton} testID="results-save" />
          </>
        ) : undefined
      }
    >
      <OfflineNotice offline={scan.offline} savedAt={scan.savedAt} />
      {analysis.flags.length ? (
        <Summary
          counts={counts}
          clashes={clashingProducts(analysis.interactions)}
          stats={stats}
          when={fresh ? 'Just now' : shortDate(new Date(data.created_at))}
          rechecked={!fresh}
          onShowList={showIngredients}
        />
      ) : (
        <NothingToFlag stats={stats} checked={analysis.rules_checked} />
      )}

      {entries.length === 0 ? (
        <Banner tone="info" icon="search" title="No ingredient list found in this photo">
          Try again closer to the list, or type it.
        </Banner>
      ) : null}
      {note.warn ? (
        <Banner tone="warn" title={note.title}>
          {note.text}
        </Banner>
      ) : null}

      {analysis.flags.length ? (
        <>
          <SectionTitle>{skin ? `For your skin · ${skin}` : 'For your skin'}</SectionTitle>
          {analysis.flags.map((flag) => (
            <FlagCard
              key={`${flag.code}-${flag.title}`}
              flag={flag}
              onIngredient={(name) => openerFor(entries.find((entry) => entry.name === name))}
            />
          ))}
        </>
      ) : null}

      <SectionTitle>With your shelf</SectionTitle>
      {withShelf.length ? (
        withShelf.map((interaction, index) => (
          <ClashCard
            key={clashKey(interaction, index)}
            kind={interaction.kind}
            otherProduct={interaction.other_product!.name}
            ingredients={interaction.ingredients}
            reason={interaction.reason}
            interpretation={interaction.interpretation}
            citation={interaction.source}
          />
        ))
      ) : (
        <Card style={styles.noClash}>
          <Icon name="shelf" color={colors.textMuted} />
          <View style={styles.flex}>
            <Txt variant="headline">No clashes with your shelf</Txt>
            <Muted>
              {otherProducts.length
                ? `Checked against ${otherProducts.join(', ')}`
                : 'Your shelf is empty, so there’s nothing to compare yet.'}
            </Muted>
          </View>
        </Card>
      )}
      {inThisList.length ? (
        <>
          <SectionTitle>Inside this list</SectionTitle>
          {inThisList.map((interaction, index) => (
            <ClashCard
              key={clashKey(interaction, index)}
              kind={interaction.kind}
              otherProduct={null}
              ingredients={interaction.ingredients}
              reason={interaction.reason}
              interpretation={interaction.interpretation}
              citation={interaction.source}
            />
          ))}
        </>
      ) : null}

      {showList ? (
        <View
          style={styles.list}
          onLayout={(event) => {
            listY.current = event.nativeEvent.layout.y;
          }}
          testID="ingredient-list"
        >
          <View style={styles.listHeader}>
            <SectionTitle>{`All ${entries.length} ingredients · label order`}</SectionTitle>
            <Muted>{`${stats.recognised} of ${stats.total} recognised`}</Muted>
          </View>
          {entries.map((entry) => (
            <IngredientRow
              key={entry.position}
              entry={entry}
              state={entryState(entry, decisions)}
              flags={flagsFor(entry.name, analysis.flags)}
              changedTo={decisions.changed[entry.position]}
              onConfirm={() => setDecisions({ ...decisions, confirmed: [...decisions.confirmed, entry.position] })}
              onChange={(name) => setDecisions({ ...decisions, changed: { ...decisions.changed, [entry.position]: name } })}
              onOpen={openerFor(entry)}
            />
          ))}
          {!note.warn ? (
            <View style={styles.note}>
              <Icon name="info" size={15} color={colors.textMuted} />
              <Muted style={styles.flex}>{note.text}</Muted>
            </View>
          ) : null}
        </View>
      ) : null}

      <View style={styles.disclaimer}>
        <Icon name="info" size={15} color={colors.textMuted} />
        <Muted style={styles.flex}>
          DewBetter explains ingredients using cited sources. It isn’t medical advice. If something worries you, a
          dermatologist can help.
        </Muted>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: space.md, gap: space.sm },
  summary: { marginTop: -26, padding: space.md, gap: 10, ...shadow.raised },
  summaryTop: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' },
  pills: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  strong: { fontFamily: fonts.bold, color: colors.text },
  nothing: { gap: space.sm },
  orb: {
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: colors.primarySoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  noClash: { flexDirection: 'row', alignItems: 'center', gap: 10, borderRadius: radius.md },
  list: { gap: space.xxs, marginTop: space.xxs },
  listHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: space.xxs },
  note: { flexDirection: 'row', gap: 6, alignItems: 'flex-start', marginTop: space.xs },
  disclaimer: {
    flexDirection: 'row',
    gap: space.xs,
    alignItems: 'flex-start',
    paddingVertical: space.sm,
    paddingHorizontal: 14,
    borderRadius: radius.md,
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: colors.lineDashed,
    marginTop: space.xs,
  },
  loading: { gap: space.sm, marginTop: space.md },
  loadingRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  flex: { flex: 1 },
  center: { textAlign: 'center' },
  saveButton: { flex: 1.2 },
});
