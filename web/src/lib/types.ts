// Shapes returned by /api/v1 (src/classy/web/api.py).
export interface Session {
  authenticated: boolean;
  setup_needed: boolean;
  configured: boolean;
  min_length: number;
}

export interface Overview {
  counts: Record<string, number>;
  configured: boolean;
  busy: boolean;
  run: { id: number; done?: number; to_classify?: number } | null;
  footer: {
    last_run: { id: number; status: string; when: string } | null;
    last_check: string | null;
    next_run: string | null;
  };
}

export interface About {
  version: string;
  commit: string;
}

export interface Changelog {
  versions: { version: string; date: string | null; text: string }[];
  history_url: string | null;
}

// GET /home: raw figures (src/classy/web/home.py); the page writes the words and draws.
export interface Home {
  counts: { ok: number; review: number; disagreement: number; error: number };
  total: number;
  settled: number;
  speed: { s_per_note: number; run_id: number } | null;
  last_run: { id: number; status: string; when: string } | null;
  next_run: string | null;
  last_check: string | null;
  categories: { name: string; level: number | null; count: number }[];
  agreement: { all: number; majority: number; none: number } | null;
  runs: { id: number; when: string; status: string; done: number; s_per_note: number | null }[];
}

export interface Note {
  path: string;
  current: string | null;
  proposed: string | null;
  confidence: number | null;
  votes: Record<string, number>;
  mixed: boolean;
  reason: string | null;
  motives: { code: string; text: string }[];
  action: string | null;
  since: string;
}

export interface CategoryRef {
  name: string;
  level: number;
}

export interface Notes {
  rows: Note[];
  categories: CategoryRef[];
}

export interface Run {
  id: number;
  kind: string;
  started: string;
  status: string;
  model: string;
  stats: Record<string, number | undefined>;
  error: string | null;
}

export interface Runs {
  runs: Run[];
  counts: Record<string, number>;
  categories: Record<string, number>;
  next_run: string | null;
  busy: boolean;
}

export interface Schedule {
  cron: string;
  enabled: boolean;
}

export type Value = string | number | boolean | Schedule[];

export interface Field {
  name: string;
  label: string;
  group: string;
  kind: 'text' | 'int' | 'float' | 'bool' | 'secret' | 'pem' | 'model' | 'category' | 'choice' | 'schedules';
  choices: string[];
  help: string;
}

export interface Category {
  name: string;
  label: string;
  description: string;
  level: number;
  level_label: string;
  replaced_by: string | null;
}

export interface SettingsData {
  values: Record<string, Value>;
  secrets_set: Record<string, boolean>;
  fields: Field[];
  groups: { name: string; help: string }[];
  max_schedules: number;
  configured: boolean;
  kura: { version: string | null; cause: string | null };
  ollama: { version: string | null; models: { name: string; label: string }[] };
  max_context: number | null;
  categories: Category[];
  active_categories: string[];
}
