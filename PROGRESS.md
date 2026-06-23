# Dojo — Progress Log

Adaptive governance trainer (two-agent terminal app + real persistence layer).
Intern: Zaid. Development track. Teaching project — explain every step.

**To resume in a new session:** open Claude Code in this folder and say
**"read PROGRESS.md and continue."**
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
6. **Store I/O layer (the hands)** — `src/store/store.py`: the only module that touches
   disk. `Store` loads/saves learner profiles, exposes the scenario bank read-only, and
   `record_session()` does the schema's three-step line: append session → `recompute_derived`
   → atomic save. New learners are built source-only and run through `recompute_derived` too,
   so even a zero-session profile's derived fields are computed, never hand-written.
7. **Store test passing** — `tests/test_store.py`: replays the sample's three sessions through
   a fresh `Store` on a temp dir, writes to disk, reloads, and gets the committed sample's
   derived fields back byte-for-byte. Run: `python tests/test_store.py`.

## Decisions locked (see SCHEMA.md "Design decisions")

- Branching: **AI-driven** (no authored option tree).
- Resume scope: **between scenarios** (only completed sessions persisted).
- Derived rules pinned in `derive.py`: strength avg ≥ 2.5, weakness ≤ 1.5;
  level = replay bands in time order (strong→up, needs_support→down, developing→stay).
- **Storage layout: one JSON file per learner** at `data/learners/<id>.json` (the last
  open item from SCHEMA.md). Filename is the index; saves are isolated + atomic. `data/`
  is gitignored. Swapping to SQLite later touches only `store.py`.

## Next step (start here)

The store (brain + hands) is done. Move on to the **agents**, starting with the
**evaluator subagent** — the piece that turns a learner's free-text decisions into the
four 0–3 `scores` that `record_session` consumes:
- Input: a scenario (`situation` + `decision_points` with their `good_move` anchors) and
  the learner's answers. Output: `{ scores: {compliance, risk_awareness, practicality,
  justification}, feedback }`. `total`/`band` are derived downstream — don't ask the model
  for them.
- Wire it with the Claude Agent SDK on the Netveva Claude subscription
  (sign in via `claude` → `/login`; **never** set `ANTHROPIC_API_KEY`). `pip install claude-agent-sdk`.
- The scoring anchors already live per-beat in `seed_scenarios.json` (`good_move` +
  `dimensions`), so the evaluator has something concrete to score against.

## After that

- Game master agent (runs + generates scenarios, resumes a returning learner via
  `Store.get_or_create_learner` + `profile["resume"]`).
- `main.py` loop wiring game master + evaluator + `Store` together.
