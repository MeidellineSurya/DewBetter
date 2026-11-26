// What an ingredient list means for this user: flags, never-together findings, and each entry's
// match. Shared by scan results and product pages.

import { Linking, Pressable, StyleSheet, Text, View } from 'react-native';

import type { AnalysisOut, FlagOut, FlagSeverity, InteractionOut } from '../api/types';
import { interactionLabel, matchLabel, SEVERITY_ORDER, severityLabel } from '../lib/labels';
import { colors, space, type } from '../theme';
import { Card, Muted, Pill, SectionTitle } from './ui';

const SEVERITY_TONE: Record<FlagSeverity, 'warning' | 'caution' | 'info'> = {
  warning: 'warning',
  caution: 'caution',
  info: 'info',
};

function FlagCard({ flag }: { flag: FlagOut }) {
  return (
    <Card style={{ borderLeftWidth: 4, borderLeftColor: colors[SEVERITY_TONE[flag.severity]] }}>
      <Pill tone={SEVERITY_TONE[flag.severity]}>{severityLabel(flag.severity)}</Pill>
      <Text style={styles.title}>{flag.title}</Text>
      <Text style={styles.body}>{flag.message}</Text>
      <Muted>Found: {flag.ingredients.join(', ')}</Muted>
      {flag.sources.map((source) => (
        <Pressable key={source.url} accessibilityRole="link" onPress={() => Linking.openURL(source.url)}>
          <Text style={styles.link} numberOfLines={2}>
            {source.title}
          </Text>
        </Pressable>
      ))}
    </Card>
  );
}

function InteractionCard({ interaction }: { interaction: InteractionOut }) {
  const [here, there] = interaction.ingredients;
  return (
    <Card>
      <Pill tone="caution">{interactionLabel(interaction.kind)}</Pill>
      <Text style={styles.title}>
        {interaction.other_product
          ? `${here} and ${there} in ${interaction.other_product.name}`
          : `${here} and ${there}, both in this list`}
      </Text>
      <Text style={styles.body}>{interaction.reason}</Text>
      <Muted>{interaction.source}</Muted>
    </Card>
  );
}

type Props = { analysis: AnalysisOut };

export default function AnalysisView({ analysis }: Props) {
  const flags = [...analysis.flags].sort(
    (a, b) => SEVERITY_ORDER.indexOf(a.severity) - SEVERITY_ORDER.indexOf(b.severity),
  );
  const unrecognized = analysis.ingredients.filter((entry) => entry.match === null).length;

  return (
    <View style={styles.view}>
      <SectionTitle>For your skin</SectionTitle>
      {flags.length === 0 ? <Muted>Nothing to flag for your profile.</Muted> : null}
      {flags.map((flag) => (
        <FlagCard key={`${flag.code}:${flag.title}`} flag={flag} />
      ))}

      <SectionTitle>With your other products</SectionTitle>
      {analysis.interactions.length === 0 ? (
        <Muted>No never-together rules apply.</Muted>
      ) : null}
      {analysis.interactions.map((interaction, index) => (
        <InteractionCard key={index} interaction={interaction} />
      ))}

      <SectionTitle>Ingredients ({analysis.ingredients.length})</SectionTitle>
      {unrecognized > 0 ? (
        <Muted>
          {unrecognized} not recognized: these aren’t in the ingredient database, or are other text
          from the label. Nothing is flagged for them.
        </Muted>
      ) : null}
      <Card style={styles.list}>
        {analysis.ingredients.map((entry) => {
          const match = matchLabel(entry.match);
          return (
            <View key={entry.position} style={styles.entry}>
              <Text style={styles.entryName}>{entry.name}</Text>
              <Text
                style={[
                  styles.entryMatch,
                  match.tone === 'check' && { color: colors.caution },
                  match.tone === 'unknown' && { color: colors.muted, fontStyle: 'italic' },
                ]}
              >
                {match.text}
              </Text>
            </View>
          );
        })}
      </Card>
    </View>
  );
}

const styles = StyleSheet.create({
  view: { gap: space.md },
  title: { fontSize: type.title, fontWeight: '600', color: colors.text },
  body: { fontSize: type.body, color: colors.text, lineHeight: 21 },
  link: { fontSize: type.small, color: colors.info, textDecorationLine: 'underline' },
  list: { gap: 0, paddingVertical: space.sm },
  entry: {
    paddingVertical: space.sm,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
    gap: 2,
  },
  entryName: { fontSize: type.body, color: colors.text },
  entryMatch: { fontSize: type.small, color: colors.ok },
});
