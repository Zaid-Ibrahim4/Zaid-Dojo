# Dojo Data Schema (draft v1)

Two entities: the **Learner Profile** and the **Session Record**.
A profile *has many* session records (its history).

## Field classes (the spine of this design)

Every field is tagged with one of three classes. This is the most important
idea in the schema — it tells you what you must protect and what you can throw
away and recompute.

- `[source]`   Source of truth. The only data you must persist accurately.
- `[snapshot]` A frozen copy of data that lives somewhere else, captured so a
               historical record stays true forever even if the original changes.
- `[derived]`  Computed from `[source]` data. Safe to delete and recompute.
               We may *cache* it for convenience, but it is never authoritative.

Vocabulary (shared by `level` and `band`): `needs_support`, `developing`, `strong`.
Dimensions (the rubric's four axes): `compliance`, `risk_awareness`, `practicality`, `justification`.

---

## 1. Learner Profile

```json
{
  "schema_version": 1,
  "learner_id": "demo-001",
  "name": "Sample Learner",
  "created": "2026-06-01",
  "last_seen": "2026-06-08T14:32:00Z",

  "level": "developing",
  "skills": {
    "compliance":     { "avg": 1.33, "count": 3 },
    "risk_awareness": { "avg": 2.67, "count": 3 },
    "practicality":   { "avg": 2.33, "count": 3 },
    "justification":  { "avg": 1.00, "count": 3 }
  },
  "strengths":  ["risk_awareness"],
  "weaknesses": ["compliance", "justification"],
  "resume": {
    "next_level": "developing",
    "focus": ["compliance", "justification"],
    "note": "Drill compliance and justification at a developing-level scenario."
  },

  "history": [ /* Session Records — see below */ ]
}
```

| Field | Type | Class | Why it exists |
|---|---|---|---|
| `schema_version` | int | meta | Lets you migrate saved data safely as the schema evolves (e.g. JSON → SQLite in Week 2). |
| `learner_id` | string | `[source]` | Stable unique key. Never reused, never changes. |
| `name` | string | `[source]` | Display name only — *not* an identifier. |
| `created` | date | `[source]` | When the profile was first made. |
| `last_seen` | datetime | `[source]` | Bumped every session. Powers "it remembers you." |
| `level` | enum | `[derived]` (stateful) | Current difficulty tier. Nudged by each session's band: `strong`→advance, `developing`→stay, `needs_support`→drop. Not a simple average — a small state machine. |
| `skills` | object | `[derived]` (cached) | Per-dimension running average + count, aggregated from history. The basis for strengths/weaknesses. |
| `strengths` | [dimension] | `[derived]` | The highest-scoring dimensions. |
| `weaknesses` | [dimension] | `[derived]` | The lowest-scoring dimensions. |
| `resume` | object | `[derived]` | Where to pick up: built from `level` + `weaknesses`. |
| `history` | [SessionRecord] | `[source]` (collection) | All of this learner's sessions. In SQLite this becomes a separate table keyed by `learner_id`. |

---

## 2. Session Record

One playthrough of one scenario.

```json
{
  "session_id": "demo-001-s1",
  "learner_id": "demo-001",
  "played_at": "2026-06-01T10:15:00Z",

  "scenario_id": "seed-01",
  "scenario_title": "The AI hiring tool",
  "scenario_level": "developing",

  "decisions": [
    "allowed auto reject with no review",
    "added candidate notice",
    "ran a bias check"
  ],

  "scores": {
    "compliance": 1,
    "risk_awareness": 3,
    "practicality": 2,
    "justification": 1
  },
  "total": 7,
  "band": "developing",
  "feedback": "Good risk instincts; weak on the legal basis and on explaining why."
}
```

| Field | Type | Class | Why it exists |
|---|---|---|---|
| `session_id` | string | `[source]` | Unique key for this playthrough. |
| `learner_id` | string | `[source]` / FK | The owner. Redundant when embedded; required once sessions are their own table. |
| `played_at` | datetime | `[source]` | When this playthrough happened. |
| `scenario_id` | string \| null | `[snapshot]`/ref | The seed scenario's id, or `null` if the game master generated it on the fly. |
| `scenario_title` | string | `[snapshot]` | Frozen copy of the scenario name. |
| `scenario_level` | enum | `[snapshot]` | The difficulty actually faced — the session's "level." Copied in so history can't lie. |
| `decisions` | [string] | `[source]` | What the learner chose at each decision point. (Upgrade path: promote to objects with per-decision scores → Option C.) |
| `scores` | object (0–3 each) | `[source]` | **The four per-dimension scores. The one thing that must be stored.** Everything about strengths/weaknesses flows from here. |
| `total` | int (0–12) | `[derived]` | Sum of `scores`. |
| `band` | enum | `[derived]` | `total` mapped through the rubric: 10–12 `strong`, 6–9 `developing`, 0–5 `needs_support`. |
| `feedback` | string | `[source]` (optional) | The evaluator's qualitative note. |

---

## The derive chain (read bottom-up to see what's authoritative)

```
resume / strengths / weaknesses / level      [derived]
        ▲
profile.skills (per-dimension averages)       [derived, cached]
        ▲
session.scores  (per-dimension, 0–3)          [SOURCE OF TRUTH]
```

If you ever delete every `[derived]` field, you must be able to rebuild all of
them from the `[source]` fields alone. That property is the test of a healthy
state layer.

## Storage note (decide in Week 2)

- **JSON**: `history` embeds session records inside the profile (shown above).
- **SQLite**: `learners` table + `sessions` table joined on `learner_id`;
  `skills`/`strengths`/`resume` become a view or are recomputed on read.

The logical schema above is the same either way — only the physical layout changes.
