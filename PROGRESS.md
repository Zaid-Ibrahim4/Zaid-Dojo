# Dojo — Progress Log

Adaptive governance trainer (two-agent terminal app + real persistence layer).
Intern: Zaid. Development track. Teaching project — explain every step.

**To resume in a new session:** open Claude Code in this folder and say
**"read PROGRESS.md and continue."**

_Last updated: 2026-06-21_

---

## Done so far

1. **Schema designed** — 3 entities in `src/store/SCHEMA.md`:
   Learner Profile, Session Record, Scenario. Every field tagged
   `[source]` / `[snapshot]` / `[derived]`. Derive chain documented.
2. **Real sample data** — `src/store/sample_learner.v1.json` (a valid v1 profile;
   the original `sample_learner.json` is kept untouched as the "before").
3. **Seed scenarios** — `src/store/seed_scenarios.json` (the 5 prose scenarios,
   now structured: situation, decision points, per-beat `good_move` + `dimensions`).
4. **Store logic (pure brain)** — `src/store/derive.py`: turns session scores
   (source of truth) into all derived fields. `recompute_derived()` is the entry point.
5. **First test passing** — `tests/test_derive.py`: proves the sample is a *fixed point*
   (recompute derived fields from sessions → identical). Run: `python tests/test_derive.py`.

## Decisions locked (see SCHEMA.md "Design decisions")

- Branching: **AI-driven** (no authored option tree).
- Resume scope: **between scenarios** (only completed sessions persisted).
- Derived rules pinned in `derive.py`: strength avg ≥ 2.5, weakness ≤ 1.5;
  level = replay bands in time order (strong→up, needs_support→down, developing→stay).

## Next step (start here)

Build the **Store I/O layer** — the other half of the store:
- A `Store` class (suggested `src/store/store.py`).
- **Recommended layout (needs Zaid's confirm):** JSON, one file per learner at
  `data/learners/<learner_id>.json`; find a returning learner by id.
- Load the scenario bank from `seed_scenarios.json`.
- `record_session()` = append a completed session, then call `recompute_derived`, then save.
- Keep all disk access inside `Store` so a later swap to SQLite touches only that class.

## After that

- Evaluator subagent (scores decisions → bands).
- Game master agent (runs + generates scenarios, resumes a returning learner).
- Wire agents with the Claude Agent SDK on the Netveva Claude subscription
  (sign in via `claude` → `/login`; never set `ANTHROPIC_API_KEY`).
