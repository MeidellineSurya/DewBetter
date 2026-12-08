// Shapes of the API's requests and responses. Each type mirrors the backend Pydantic schema of
// the same name (backend/app/schemas/); the API's /docs page shows them all. Written by hand
// rather than generated, see DECISION_LOG.md D-039. Dates are ISO 8601 strings; IDs are UUIDs.

// --- auth --------------------------------------------------------------------------------------

export type TokenPair = {
  access_token: string;
  refresh_token: string;
  token_type: 'bearer';
  expires_in: number; // seconds until the access token expires
};

// --- profile -----------------------------------------------------------------------------------

export type SkinType = 'normal' | 'dry' | 'oily' | 'combination';
export type SkinConcern = 'acne' | 'aging' | 'hyperpigmentation' | 'redness';

export type MatchMethod = 'exact' | 'alias' | 'fuzzy';

export type MatchOut = {
  ingredient_id: string;
  inci_name: string;
  method: MatchMethod; // fuzzy: chosen by spelling similarity, worth confirming
  score: number;
};

export type AvoidedIngredientIn = { name: string; reason?: string | null };
export type AvoidedIngredientOut = { name: string; reason: string | null; match: MatchOut | null };

export type ProfileIn = {
  skin_type: SkinType | null;
  is_sensitive: boolean;
  concerns: SkinConcern[];
  avoided_ingredients: AvoidedIngredientIn[];
};

export type ProfileOut = {
  skin_type: SkinType | null;
  is_sensitive: boolean;
  concerns: SkinConcern[];
  avoided_ingredients: AvoidedIngredientOut[];
  updated_at: string;
};

// --- analysis (scans and products) ---------------------------------------------------------

export type FlagSeverity = 'warning' | 'caution' | 'info';
export type InteractionKind = 'avoid_same_day' | 'avoid_same_session' | 'use_with_caution';

export type EntryOut = { position: number; name: string; match: MatchOut | null };
export type SourceOut = { title: string; url: string };

/** The profile answers that made a flag apply ("Shown because: dry · sensitive · acne"). */
export type ShownBecauseOut = {
  everyone: boolean; // the flag applies to everyone
  avoid_list: boolean; // the person listed the ingredient to avoid
  sensitive: boolean;
  skin_type: SkinType | null;
  concerns: SkinConcern[];
};

export type FlagOut = {
  code: string;
  severity: FlagSeverity;
  title: string;
  message: string;
  ingredients: string[]; // the entries that triggered it, as written
  sources: SourceOut[]; // empty for avoided ingredients: the source is the user
  shown_because: ShownBecauseOut;
};

export type ProductRefOut = { id: string; name: string };

export type InteractionOut = {
  kind: InteractionKind;
  reason: string; // in the source's own terms
  interpretation: string | null; // where DewBetter's rule goes further than its source
  source: string; // citation
  ingredients: string[]; // [the entry in this list, the other ingredient]
  other_product: ProductRefOut | null; // null: both are in this list
};

/** What a list was checked against, for "Nothing to flag". */
export type RulesCheckedOut = { skin_checks: number; pairing_rules: number };

export type AnalysisOut = {
  ingredients: EntryOut[];
  flags: FlagOut[];
  interactions: InteractionOut[];
  rules_checked: RulesCheckedOut;
};

// --- scans ---------------------------------------------------------------------------------

export type CleanupMethod = 'model' | 'splitter' | 'splitter_fallback';

export type ScanOut = {
  id: string;
  input_method: 'photo_ocr' | 'typed';
  raw_text: string;
  cleaned_ingredients: string[] | null;
  cleanup_method: CleanupMethod | null;
  product_id: string | null;
  created_at: string;
};

export type ScanWithAnalysisOut = ScanOut & { analysis: AnalysisOut };

// --- products ------------------------------------------------------------------------------

export type ProductIngredientOut = { position: number; name: string; match: MatchOut | null };

export type ProductIn = {
  name: string;
  brand?: string | null;
  notes?: string | null;
  ingredients?: string[];
};

export type ProductUpdate = Partial<ProductIn>;

export type ProductOut = {
  id: string;
  name: string;
  brand: string | null;
  notes: string | null;
  ingredients: ProductIngredientOut[];
  created_at: string;
  updated_at: string;
};

// --- routines ------------------------------------------------------------------------------

export type TimeOfDay = 'am' | 'pm' | 'both' | 'either';

// A tagged union, like the backend's: `kind` says which other field is present.
export type Frequency =
  | { kind: 'daily' }
  | { kind: 'every_n_days'; every_n_days: number }
  | { kind: 'times_per_week'; times_per_week: number }
  | { kind: 'weekdays'; weekdays: number[] }; // 0 = Monday ... 6 = Sunday

export type ScheduleRuleIn = { time_of_day: TimeOfDay; frequency: Frequency };

export type ScheduleRuleOut = {
  product_id: string;
  product_name: string;
  time_of_day: TimeOfDay;
  frequency: Frequency;
};

export type RoutineIn = { name: string; is_active?: boolean };

export type RoutineOut = {
  id: string;
  name: string;
  is_active: boolean;
  rules: ScheduleRuleOut[];
  created_at: string;
  updated_at: string;
};

// --- never-together marks ------------------------------------------------------------------

export type ConflictOut = {
  id: string;
  source: 'ingredient_rule' | 'user';
  products: ProductRefOut[];
  kind: InteractionKind;
  reason: string | null;
  interpretation: string | null;
  source_citation: string | null;
  ingredients: string[] | null;
  note: string | null;
  created_at: string;
};

// --- one ingredient ----------------------------------------------------------------------------

export type IngredientOut = {
  id: string;
  inci_name: string;
  in_cosing: boolean; // false: added by DewBetter, see added_by_dewbetter
  other_names: { name: string; source: SourceOut }[];
  functions: string[]; // CosIng's terms, e.g. "BUFFERING": its role in the formula
  added_by_dewbetter: { description: string; sources: SourceOut[] } | null;
  groups: { key: string; label: string; interpretation: string | null; sources: SourceOut[] }[];
  flags_for_you: {
    code: string;
    severity: FlagSeverity;
    title: string;
    sources: SourceOut[];
    shown_because: ShownBecauseOut;
  }[];
  pairing_rules: {
    kind: InteractionKind;
    with_group: string;
    reason: string;
    interpretation: string | null;
    sources: SourceOut[];
  }[];
};

// --- Google Calendar -----------------------------------------------------------------------

export type GoogleState = 'unavailable' | 'not_connected' | 'connected' | 'needs_reconnect';

/** Usual times, as "HH:MM:SS" in the person's own time zone. */
export type CalendarPreferences = { morning_time: string; evening_time: string; time_zone: string | null };

export type CalendarOut = {
  google: GoogleState; // unavailable: this server has no Google client set up
  connected_at: string | null;
  has_calendar: boolean; // a DewBetter calendar exists in their Google account
  last_copied_at: string | null;
  preferences: CalendarPreferences;
};

export type DisconnectOut = { calendar_removed: boolean; access_ended: boolean };

// --- plans (DECISION_LOG.md D-054) ---------------------------------------------------------------

export type PlanStatus = 'drafting' | 'review' | 'approved' | 'discarded' | 'failed';
export type Part = 'am' | 'pm';

export type PlanSessionOut = {
  part: Part;
  start_time: string; // "22:00:00", local to the person
  time_set_by: 'usual' | 'planner' | 'person';
  products: { product_name: string; routine_name: string }[]; // in application order
};

export type PlanDayOut = {
  day: string; // "2026-12-10"
  busy: string[]; // "19:00–23:45": busy times touching this day's mornings and evenings
  sessions: PlanSessionOut[];
  open_questions: Part[];
};

export type PlanChoiceOut = {
  label: string;
  detail: string | null;
  kind: 'time' | 'move' | 'skip' | 'swap' | 'pick_time';
};

export type PlanQuestionOut = {
  id: string;
  position: number;
  kind: 'busy' | 'short';
  day: string;
  part: Part;
  title: string;
  detail: string;
  ruled_out: string[];
  choices: PlanChoiceOut[];
  answer: number | null;
  answered_time: string | null;
};

/** The person's wishes as the planner read them, for them to check before approving. */
export type PlanWishesOut = {
  understood: string[]; // "Keep Saturday and Sunday light"
  unread: string[]; // what couldn't be used, in their own words
  not_kept: string[]; // wishes the routines' rules didn't allow this week, and why
};

export type PlanOut = {
  id: string;
  first_day: string;
  last_day: string;
  status: PlanStatus;
  planned_by: 'assistant' | 'rules' | null;
  model: string | null;
  note: string | null; // why the rules planned it, or why planning failed
  wishes: string | null; // what to plan around, as the person wrote it (D-062)
  wishes_read: PlanWishesOut | null;
  calendar_checked: boolean;
  copy_status: 'not_copied' | 'copying' | 'copied' | 'failed';
  approved_at: string | null;
  created_at: string;
  progress: { steps: number; doing: string | null };
  summary: { sessions: number; open_questions: number; kept_apart: string[] };
  days: PlanDayOut[];
  questions: PlanQuestionOut[];
};

/** One step of how a plan was made. */
export type PlanStepOut = {
  position: number;
  kind: 'note' | 'model' | 'tool' | 'nudge' | 'person';
  text: string | null;
  tool: string | null;
  arguments: Record<string, unknown> | null;
  result: Record<string, unknown> | null;
  duration_ms: number | null;
  prompt_tokens: number | null;
  output_tokens: number | null;
  created_at: string;
};
