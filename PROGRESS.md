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
8. **Evaluator subagent (first agent)** — `src/agents/evaluator.py`, on the **Claude Agent SDK**
   (`claude_agent_sdk`, subscription login — never `ANTHROPIC_API_KEY`). Same pure/effectful split
   as the store: pure `build_eval_prompt` / `parse_evaluation` / `validate_evaluation`, plus one
   `async evaluate()` that runs the model. Returns `{scores, feedback}` (the `record_session`
   contract); `total`/`band` stay derived. No tools, `max_turns=1`.
9. **Evaluator test passing** — `tests/test_evaluator.py`: network-free checks of prompt content,
   JSON recovery (plain/fenced/chatty), and validation guards. Run: `python tests/test_evaluator.py`.
10. **Live end-to-end verified** — `examples/run_evaluator.py` (run after `claude` → `/login`):
   load scenario → evaluator scores it → `record_session` → derive recomputes. Confirmed working:
   the model flagged *justification* weakest and derive's resume note independently agreed.
11. **Game master agent (the orchestrator)** — `src/agents/game_master.py`. Deliberately **plain
   Python**, not a second LLM (the only model call per session is the evaluator subagent), so the
   agent/subagent hand-off is visible and testable. Same pure/effectful split: pure
   `choose_scenario` / `build_session` / `played_scenario_ids` / formatting, plus effectful
   `collect_decisions` / `play_one` / `main` with injected `input_fn`/`output_fn`/`evaluate`.
   `play_one` is the full chain: load profile → read `resume.next_level` → pick a seed via the bank
   → collect free-text answers → **evaluator scores** → `record_session` → derive recomputes.
   `choose_scenario` degrades gracefully when a tier has no seeds (e.g. `needs_support`) and never
   crashes when every scenario is played.
12. **Game master test passing** — `tests/test_game_master.py`: network-free. Covers selection
   (unplayed-at-level, skip played, empty-tier fallback, all-played replay), the session-record
   shape, the collect loop via a fake console, and a FULL `play_one` through a temp `Store` with a
   fake evaluator (proves store + derive without a model call). Run: `python tests/test_game_master.py`.
13. **Wired in `src/main.py`** — the starter stub is replaced with the real entry point: identify
   learner (new vs returning greeting) → loop `play_one` → "play another?". Run: `python src/main.py`
   (after `claude` → `/login`).
14. **Scenario author subagent (second subagent)** — `src/agents/scenario_author.py`, on the
   **Claude Agent SDK** (subscription login). Same four-step contract as the evaluator
   (instruct → JSON → parse → **validate**), but `validate_scenario` now guards a whole nested
   **Scenario** structure against `SCHEMA.md`, not just four ints — a malformed scenario would break
   `collect_decisions` downstream. Pure `build_author_prompt` / `parse_scenario` / `validate_scenario`
   + one effectful `generate()` (no tools, `max_turns=1`, `effort="medium"`). The model supplies only
   CONTENT; we stamp the identity fields (`scenario_id`, `source="generated"`, `schema_version`,
   `generated_from`, and re-numbered `dp1..dpN` ids). Targeting input is `resume.next_level` +
   `resume.focus`, so the **state layer feeds generation** — each round drills the learner's weakest
   dimensions. The loop closes: scores → weaknesses → focus → next scenario.
15. **Wired into the game master** — `game_master.py` now has effectful `next_scenario()`: it asks the
   author for a fresh scenario and **falls back to the seed bank** (`choose_scenario`) if generation
   is unavailable (not logged in / billing). `play_one` injects `generate=` alongside `evaluate=`, so
   both subagent calls are fakeable. The orchestrator now coordinates **two** subagents (author →
   evaluator). Pure helpers added: `played_titles`, `next_scenario_id`.
16. **Author test passing** — `tests/test_scenario_author.py`: network-free checks of prompt content,
   JSON recovery, identity stamping, dp re-numbering, dimension filtering, and the full set of schema
   rejections. `tests/test_game_master.py` extended: a faked `generate` proves `play_one` plays a
   GENERATED scenario, and a failing generator proves the bank fallback. Run both with
   `python tests/test_scenario_author.py` and `python tests/test_game_master.py`. **All pass.**
17. **Live author smoke run** — `examples/run_scenario_author.py` (after `claude` → `/login`): reads a
   learner's resume, generates a scenario aimed at their focus, prints it, confirms it validated.

## Decisions locked (see SCHEMA.md "Design decisions")

- Branching: **AI-driven** (no authored option tree).
- Resume scope: **between scenarios** (only completed sessions persisted).
- Derived rules pinned in `derive.py`: strength avg ≥ 2.5, weakness ≤ 1.5;
  level = replay bands in time order (strong→up, needs_support→down, developing→stay).
- **Storage layout: one JSON file per learner** at `data/learners/<id>.json` (the last
  open item from SCHEMA.md). Filename is the index; saves are isolated + atomic. `data/`
  is gitignored. Swapping to SQLite later touches only `store.py`.

## Next step (start here)

The full agent system is now built and **green in tests**: orchestrator (game master) +
two subagents (author generates, evaluator scores) + persistence/derive. Both model calls
are still only proven with FAKES. The remaining gap is the **live run of the real thing**:

1. **Live smoke-test the author alone (cheap, one model call).** After `claude` → `/login`,
   run `python examples/run_scenario_author.py`. Confirm a coherent, on-level scenario comes
   back, that its `decision_points` lean on the learner's `focus` dimensions, and that it
   printed `source='generated'` (i.e. it passed `validate_scenario`).

2. **Live smoke-test the FULL app.** Run `python src/main.py`, play as a new learner, and
   confirm the new order: a scenario is **generated** ("A fresh scenario was written for
   you."), the real evaluator scores it, the session commits, and `data/learners/<id>.json`
   appears with computed derived fields. Re-run with the same id and confirm the
   **returning-learner resume** greeting + that the next generated scenario targets the
   weaknesses derive recorded. (Windows console may render em-dashes as `�` — display only;
   the JSON on disk is correct.)

Things to watch on the live run:
- **Latency** — generation adds a second model call per round; if it feels slow, drop the
  author's `effort` from `"medium"` to `"low"` in `scenario_author.generate`.
- **Fallback** — if you're not logged in, you'll see "Falling back to the scenario bank" and
  a seed plays instead. That's the graceful-degradation path working, not a bug.

Possible follow-ups (not required for the loop to work):
- **Persist generated scenarios** for audit/replay (e.g. a `data/generated/` log). Today the
  session record snapshots `scenario_id`/`title`/`level`, so the loop is self-contained
  without it.
- **Factor the SDK round-trip** — `generate` and `evaluate` now duplicate ~20 lines of SDK
  plumbing + `_explain_agent_error`. If a third model-calling agent appears, lift it into a
  shared `agent_runtime.py` helper.

Reference: author wiring in `examples/run_scenario_author.py`; the full loop is `play_one`
(and `next_scenario`) in `src/agents/game_master.py`.

## Notes / gotchas

- Agent SDK introspected at v0.2.107: `query(prompt=, options=ClaudeAgentOptions(...))` →
  async stream; read `AssistantMessage.content` (`TextBlock.text`), final text on
  `ResultMessage.result`. `AssistantMessage.error` surfaces `authentication_failed` etc.
- Windows console may render em-dashes in printed feedback as `�`; the UTF-8 JSON on disk
  is correct — display-only.
