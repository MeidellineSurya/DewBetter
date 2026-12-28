// One question about the proposed week (DECISION_LOG.md D-054). It states the problem, what's
// due, and what was ruled out and why; the choices are concrete, and "I'll pick a time" is there
// whenever a busy time is the problem. The words come from the plan's checks, not the model,
// so they can't misstate the person's calendar.

import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import * as api from '../api/endpoints';
import type { PlanOut, PlanQuestionOut } from '../api/types';
import Icon from '../components/Icon';
import { Button, ErrorText, Muted, Screen, SectionTitle, TopBar, Txt } from '../components/ui';
import { useCachedResource } from '../hooks/useCachedResource';
import { choiceButton, nextQuestion } from '../lib/plans';
import { shiftTime, timeLabel } from '../lib/times';
import type { RootStackScreenProps } from '../navigation/types';
import { writeCache } from '../storage/cache';
import { colors, fonts, radius, space, touch } from '../theme';

const STEP_MINUTES = 15;

/** Where "I'll pick a time" starts: the session's time now, or the usual time of day. */
function startingTime(plan: PlanOut, question: PlanQuestionOut): string {
  const session = plan.days
    .find((day) => day.day === question.day)
    ?.sessions.find((s) => s.part === question.part);
  return session?.start_time ?? (question.part === 'am' ? '07:30:00' : '22:00:00');
}

export default function PlanQuestionScreen({ navigation, route }: RootStackScreenProps<'PlanQuestion'>) {
  const { planId, questionId } = route.params;
  const plan = useCachedResource(`plan:${planId}`, () => api.getPlan(planId));
  const question = plan.data?.questions.find((q) => q.id === questionId);
  const open = plan.data?.questions.filter((q) => q.answer === null) ?? [];
  const [chosen, setChosen] = useState(0);
  const [picked, setPicked] = useState<string>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  if (!plan.data || !question) {
    return (
      <Screen>
        <TopBar onBack={() => navigation.goBack()} icon="close" />
        <ErrorText>{plan.error ?? ''}</ErrorText>
      </Screen>
    );
  }
  const data = plan.data;
  const choice = question.choices[chosen];
  const picking = choice?.kind === 'pick_time';
  const time = picked ?? startingTime(data, question);

  async function answer() {
    setError('');
    setSaving(true);
    try {
      const updated = await api.answerQuestion(planId, questionId, chosen, picking ? timeLabel(time) : undefined);
      await writeCache(`plan:${planId}`, updated);
      const next = nextQuestion(updated);
      if (next) {
        setChosen(0);
        setPicked(undefined);
        navigation.setParams({ questionId: next.id });
      } else {
        navigation.goBack();
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save your answer.');
    } finally {
      setSaving(false);
    }
  }

  const number = data.questions.length - open.length + 1;
  return (
    <Screen
      edges={['bottom']}
      footer={
        choice ? (
          <Button
            title={choiceButton(choice, picking ? timeLabel(time) : undefined)}
            onPress={answer}
            loading={saving}
            testID="question-answer"
          />
        ) : null
      }
      testID="plan-question"
    >
      <TopBar onBack={() => navigation.goBack()} icon="close" title={`Question ${number} of ${data.questions.length}`} />
      <View style={styles.voice}>
        {data.planned_by === 'assistant' ? <Icon name="spark" color={colors.primary} /> : null}
        <SectionTitle>{data.planned_by === 'assistant' ? 'The assistant asks' : 'A question about your week'}</SectionTitle>
      </View>
      <Txt variant="title" accessibilityRole="header">
        {question.title}
      </Txt>
      <Txt variant="body">{question.detail}</Txt>
      {question.ruled_out.map((line) => (
        <View key={line} style={styles.ruledOut}>
          <Icon name="close" size={14} color={colors.textMuted} />
          <Muted style={styles.flex}>{line}</Muted>
        </View>
      ))}

      <View style={styles.choices} accessibilityRole="radiogroup">
        {question.choices.map((option, index) => {
          const selected = index === chosen;
          return (
            <Pressable
              key={option.label}
              accessibilityRole="radio"
              accessibilityState={{ selected }}
              onPress={() => setChosen(index)}
              style={[styles.choice, selected && styles.choiceOn]}
              testID={`question-choice-${index}`}
            >
              <Icon name={selected ? 'check' : option.kind === 'pick_time' ? 'chevron' : 'either'} color={selected ? colors.primary : colors.textMuted} />
              <View style={styles.flex}>
                <Txt variant="callout">{option.label}</Txt>
                {option.detail ? <Muted>{option.detail}</Muted> : null}
              </View>
            </Pressable>
          );
        })}
      </View>

      {picking ? (
        <View style={styles.picker}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Earlier"
            onPress={() => setPicked(shiftTime(time, -STEP_MINUTES))}
            style={styles.step}
          >
            <Txt variant="headline">−</Txt>
          </Pressable>
          <Txt style={styles.pickedTime} accessibilityLiveRegion="polite" testID="question-time">
            {timeLabel(time)}
          </Txt>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Later"
            onPress={() => setPicked(shiftTime(time, STEP_MINUTES))}
            style={styles.step}
          >
            <Txt variant="headline">+</Txt>
          </Pressable>
        </View>
      ) : null}
      {picking ? <Muted>Any time works, even during a busy time: you know your evening best.</Muted> : null}
      <ErrorText>{error}</ErrorText>
    </Screen>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  voice: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  ruledOut: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  choices: { gap: space.xs },
  choice: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: 56,
    paddingVertical: 10,
    paddingHorizontal: 14,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.lineStrong,
  },
  choiceOn: { borderWidth: 2, borderColor: colors.primary, backgroundColor: colors.primaryWashSelected },
  picker: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: space.md },
  step: {
    width: touch.min,
    height: touch.min,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.lineStrong,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.surface,
  },
  pickedTime: { fontFamily: fonts.mono, fontSize: 24, lineHeight: 30, color: colors.text, minWidth: 90, textAlign: 'center' },
});
