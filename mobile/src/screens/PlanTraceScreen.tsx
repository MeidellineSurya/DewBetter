// How this was planned: every step of the plan's trace (DECISION_LOG.md D-054). What the model
// said, each tool it called with its arguments and its one-line reason, what came back, the
// reminders it needed, and the person's own answers. For showing real planning steps, not only
// the final week.

import { StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { PlanStepOut } from '../api/types';
import Icon, { type IconName } from '../components/Icon';
import { Card, ErrorText, Muted, Pill, Screen, Skeleton, TopBar, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { count, stepArguments, stepNext, stepOutcome, stepWhy } from '../lib/plans';
import type { RootStackScreenProps } from '../navigation/types';
import { colors, fonts, space } from '../theme';

const KIND: Record<PlanStepOut['kind'], { icon: IconName; label: string }> = {
  note: { icon: 'info', label: 'Note' },
  model: { icon: 'spark', label: 'Model reply' },
  tool: { icon: 'routine', label: 'Tool call' },
  nudge: { icon: 'refresh', label: 'Reminder' },
  person: { icon: 'me', label: 'You' },
};

function Step({ step }: { step: PlanStepOut }) {
  const kind = KIND[step.kind];
  const refused = step.kind === 'tool' && step.result?.ok === false;
  const why = step.kind === 'tool' ? stepWhy(step) : null;
  const args = step.kind === 'tool' ? stepArguments(step) : '';
  const next = step.kind === 'tool' ? stepNext(step) : null;
  const timing = [
    step.duration_ms !== null ? `${(step.duration_ms / 1000).toFixed(1)} s` : null,
    step.prompt_tokens !== null ? `${step.prompt_tokens} → ${step.output_tokens ?? 0} tokens` : null,
  ]
    .filter(Boolean)
    .join(' · ');
  return (
    <View style={styles.step} testID={`trace-step-${step.position}`}>
      <View style={styles.rail}>
        <Txt variant="caption" color={colors.textMuted}>
          {step.position}
        </Txt>
        <Icon name={kind.icon} size={16} color={refused ? colors.avoid : colors.primary} />
      </View>
      <View style={styles.body}>
        <View style={styles.head}>
          <Txt variant="callout" style={step.kind === 'tool' ? styles.mono : undefined}>
            {step.kind === 'tool' ? step.tool : kind.label}
          </Txt>
          {timing ? <Muted>{timing}</Muted> : null}
        </View>
        {why ? <Txt variant="footnote" color={colors.textOnTint}>{`“${why}”`}</Txt> : null}
        {args ? (
          <Txt variant="inci" color={colors.textMuted} selectable>
            {args}
          </Txt>
        ) : null}
        {step.text ? <Txt variant="footnote">{step.text}</Txt> : null}
        {step.kind === 'model' && !step.text ? <Muted>Called a tool without writing anything.</Muted> : null}
        {step.kind === 'tool' ? (
          <Pill tone={refused ? 'avoid' : 'ok'} icon={refused ? 'close' : 'check'} size="sm">
            {stepOutcome(step)}
          </Pill>
        ) : null}
        {next ? <Muted>{`Next: ${next}`}</Muted> : null}
      </View>
    </View>
  );
}

export default function PlanTraceScreen({ navigation, route }: RootStackScreenProps<'PlanTrace'>) {
  const { planId } = route.params;
  const trace = useCachedResource(`plan-trace:${planId}`, () => api.getPlanTrace(planId));
  const steps = trace.data ?? [];
  const calls = steps.filter((s) => s.kind === 'tool');
  const refused = calls.filter((s) => s.result?.ok === false).length;
  const replies = steps.filter((s) => s.kind === 'model').length;

  return (
    <Screen onRefresh={trace.refresh} testID="plan-trace-screen">
      <TopBar onBack={() => navigation.goBack()} title="How this was planned" />
      <Muted>
        Every step: what the model said, each tool it called and why, and what came back. The rules a plan must keep are
        checked in code, so a refused call changed nothing.
      </Muted>
      <ErrorText>{trace.error ?? ''}</ErrorText>
      {!trace.data ? <Skeleton height={300} /> : null}
      {trace.data ? (
        <View style={styles.counts}>
          <Pill tone="neutral">{count(replies, 'model reply', 'model replies')}</Pill>
          <Pill tone="neutral">{count(calls.length, 'tool call', 'tool calls')}</Pill>
          {refused ? <Pill tone="avoid">{`${refused} refused`}</Pill> : null}
        </View>
      ) : null}
      <Card style={styles.list}>
        {steps.map((step) => (
          <Step key={step.position} step={step} />
        ))}
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  counts: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  list: { gap: space.sm },
  step: { flexDirection: 'row', gap: 10 },
  rail: { width: 28, alignItems: 'center', gap: 2, paddingTop: 2 },
  body: { flex: 1, gap: 4, alignItems: 'flex-start' },
  head: { flexDirection: 'row', alignItems: 'baseline', gap: 8, flexWrap: 'wrap' },
  mono: { fontFamily: fonts.mono },
});
