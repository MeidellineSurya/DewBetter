// One ingredient. It leads with DewBetter's group and its source, because CosIng's functions
// describe the ingredient's role in the formula and can surprise: CosIng lists glycolic acid
// only as buffering. Functions come second, in CosIng's own words (DECISION_LOG.md D-050).

import { useState } from 'react';
import { LayoutAnimation, Pressable, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { IngredientOut, SourceOut } from '../api/types';
import { clashIcon, InterpretationNote, levelOf, SourceChip } from '../components/flags';
import Icon from '../components/Icon';
import OfflineNotice from '../components/OfflineNotice';
import { Banner, Card, Heading, Muted, Pill, Screen, SectionTitle, Skeleton, TopBar, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { functionLabel, interactionLabel, positionParts, severityLabel } from '../lib/labels';
import type { RootStackScreenProps } from '../navigation/types';
import { colors, fonts, radius, space } from '../theme';

function Sources({ sources }: { sources: SourceOut[] }) {
  return (
    <View style={styles.chips}>
      {sources.map((source) => (
        <SourceChip key={source.url} source={source} />
      ))}
    </View>
  );
}

/** Five segments with this ingredient's one raised: where it sits on the label. */
function LabelOrderBar({ position, total }: { position: number; total: number }) {
  const segments = Math.min(total, 12);
  const at = Math.min(segments - 1, Math.floor(((position - 1) / total) * segments));
  return (
    <View style={styles.bar} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {Array.from({ length: segments }, (_, index) => (
        <View key={index} style={[styles.segment, index === at && styles.segmentHere]} />
      ))}
    </View>
  );
}

/** A never-together rule from this ingredient's side; the reason opens on tap. */
function PairingRule({ rule }: { rule: IngredientOut['pairing_rules'][number] }) {
  const [open, setOpen] = useState(false);
  return (
    <Card tone="clash" style={styles.pairing}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        onPress={() => {
          LayoutAnimation.configureNext(LayoutAnimation.Presets.easeInEaseOut);
          setOpen(!open);
        }}
        style={styles.pairingTop}
      >
        <Icon name={clashIcon(rule.kind)} size={16} />
        <Txt variant="headline" style={styles.flex}>
          {`${interactionLabel(rule.kind)} as ${rule.with_group}`}
        </Txt>
        <Icon name={open ? 'up' : 'down'} color={colors.textMuted} />
      </Pressable>
      {open ? (
        <>
          <Txt variant="footnote" color={colors.textOnTint}>
            {rule.reason}
          </Txt>
          {rule.interpretation ? <InterpretationNote kind={rule.kind} text={rule.interpretation} /> : null}
        </>
      ) : null}
      <Sources sources={rule.sources} />
    </Card>
  );
}

export default function IngredientScreen({ route, navigation }: RootStackScreenProps<'Ingredient'>) {
  const { ingredientId, name, position, total, context } = route.params;
  const ingredient = useCachedResource(`ingredient:${ingredientId}`, () => api.getIngredient(ingredientId));
  const data = ingredient.data;
  const where = context && position && total ? `${context} · ingredient ${position} of ${total}` : undefined;

  return (
    <Screen onRefresh={ingredient.refresh} testID="ingredient">
      <TopBar onBack={() => navigation.goBack()} title={where} />
      <OfflineNotice offline={ingredient.offline} savedAt={ingredient.savedAt} />
      <Heading>{name}</Heading>
      {ingredient.notFound ? <Banner tone="info">This ingredient isn’t in the database any more.</Banner> : null}
      {!data && !ingredient.notFound ? (
        <>
          <Skeleton height={16} width="50%" />
          <Skeleton height={110} />
          <Skeleton height={70} />
        </>
      ) : null}

      {data ? (
        <>
          <Txt variant="inci" color={colors.textMuted}>{`INCI · ${data.inci_name}`}</Txt>
          {data.other_names.length ? (
            <View style={styles.names}>
              <Muted>Also called</Muted>
              {data.other_names.map((other) => (
                <View key={other.name} style={styles.nameRow}>
                  <Txt variant="inci" style={styles.flex}>
                    {other.name}
                  </Txt>
                  <SourceChip source={other.source} />
                </View>
              ))}
            </View>
          ) : null}

          {data.added_by_dewbetter ? (
            <Card style={styles.added}>
              <Pill tone="ok" icon="drop">
                Added by DewBetter
              </Pill>
              <Txt variant="body">{data.added_by_dewbetter.description}</Txt>
              <Muted>Not in the EU CosIng database of cosmetic ingredients, so DewBetter added it, with these sources.</Muted>
              <Sources sources={data.added_by_dewbetter.sources} />
            </Card>
          ) : null}

          {data.groups.map((group) => (
            <Card key={group.key} style={styles.group}>
              <Txt variant="label" color={colors.primary}>
                DewBetter group
              </Txt>
              <Txt variant="headline">{group.label.charAt(0).toUpperCase() + group.label.slice(1)}</Txt>
              {group.interpretation ? <Muted>{group.interpretation}</Muted> : null}
              <Sources sources={group.sources} />
            </Card>
          ))}

          <SectionTitle>Listed functions (EU CosIng database)</SectionTitle>
          {data.functions.length ? (
            <>
              {data.functions.map((term) => (
                <View key={term} style={styles.function}>
                  <Txt variant="callout" style={styles.flex}>
                    {functionLabel(term)}
                  </Txt>
                  <Txt variant="inci" color={colors.textMuted}>
                    {term}
                  </Txt>
                </View>
              ))}
              <Muted>
                These describe the ingredient’s role in the formula, not a promised result, so they can surprise you.
              </Muted>
            </>
          ) : (
            <View style={styles.empty}>
              <Muted>
                {data.in_cosing
                  ? 'No function listed in the EU CosIng database.'
                  : 'None: the EU CosIng database doesn’t list this ingredient.'}
              </Muted>
            </View>
          )}

          {position && total ? (
            <>
              <SectionTitle>Where it sits on this label</SectionTitle>
              <LabelOrderBar position={position} total={total} />
              <Muted>
                <Txt variant="footnote" style={styles.strong}>
                  {positionParts(position, total).rank}
                </Txt>
                {`, ${positionParts(position, total).where}. Labels list larger amounts first; below about 1% the order can vary.`}
              </Muted>
            </>
          ) : null}

          {data.flags_for_you.length ? (
            <>
              <SectionTitle>Flags it’s part of, for you</SectionTitle>
              {data.flags_for_you.map((flag) => {
                const level = levelOf(flag.severity);
                return (
                  <Card key={`${flag.code}-${flag.title}`} style={styles.flag}>
                    <Pill tone={level.tone} icon={level.icon}>
                      {severityLabel(flag.severity)}
                    </Pill>
                    <Txt variant="headline">{flag.title}</Txt>
                    {flag.sources.length ? <Sources sources={flag.sources} /> : null}
                  </Card>
                );
              })}
            </>
          ) : null}

          {data.pairing_rules.length ? (
            <>
              <SectionTitle>Pairing rules</SectionTitle>
              {data.pairing_rules.map((rule) => (
                <PairingRule key={`${rule.kind}-${rule.with_group}`} rule={rule} />
              ))}
            </>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  names: { gap: 4 },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  added: { gap: space.xs },
  group: { gap: 6 },
  function: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingVertical: 10,
    paddingHorizontal: space.sm,
    backgroundColor: colors.surface,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.line,
  },
  empty: {
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: colors.lineDashed,
    borderRadius: 14,
    paddingVertical: space.sm,
    paddingHorizontal: space.sm,
  },
  bar: { flexDirection: 'row', gap: 3, alignItems: 'center' },
  segment: { flex: 1, height: 10, borderRadius: 3, backgroundColor: colors.primarySegment },
  segmentHere: { height: 16, borderRadius: 4, backgroundColor: colors.primary },
  strong: { fontFamily: fonts.bold, color: colors.text },
  flag: { gap: 6, borderRadius: radius.md },
  pairing: { gap: 6 },
  pairingTop: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  flex: { flex: 1 },
});
