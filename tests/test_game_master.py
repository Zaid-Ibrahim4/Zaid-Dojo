"""Check the game master's logic -- no model call, no real console input.

Like the evaluator tests, the one thing we can't pin down (the live model) is
left to the smoke run. Everything else -- scenario selection, the session
record shape, the narration/collection loop, and even a FULL play_one through a
temp store -- is deterministic, so we drive it here with fakes.

Run it directly:  python tests/test_game_master.py
"""
import asyncio
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.join(HERE, "..", "src", "agents")
STORE = os.path.join(HERE, "..", "src", "store")
sys.path.insert(0, AGENTS)
sys.path.insert(0, STORE)

import game_master as gm   # noqa: E402
import store as store_mod  # noqa: E402


def check(ok, name, cond):
    print(f"  {'OK  ' if cond else 'FAIL'}  {name}")
    return ok and cond


def fake_input(answers):
    """Return an input_fn that yields canned answers in order."""
    it = iter(answers)
    return lambda _prompt="": next(it)


async def fake_evaluate(scenario, decisions):
    """A network-free stand-in for the evaluator subagent."""
    return {"scores": {d: 2 for d in gm.DIMENSIONS},
            "feedback": "solid across the board"}


async def fake_generate(*, level, focus, scenario_id, generated_from=None,
                        avoid_titles=None):
    """A network-free stand-in for the scenario_author subagent.

    Mirrors the real `generate` signature and returns a valid generated scenario
    at the requested level, so the game master can run end-to-end without a model.
    """
    return {
        "schema_version": 1,
        "scenario_id": scenario_id,
        "title": f"Generated dilemma ({level})",
        "source": "generated",
        "level": level,
        "topic": "synthetic_test_topic",
        "situation": "A made-up situation for the test.",
        "decision_points": [
            {"id": "dp1", "prompt": "First call?",
             "good_move": "Do the right thing.", "dimensions": list(focus[:1])},
            {"id": "dp2", "prompt": "Second call?",
             "good_move": "Justify it.", "dimensions": ["justification"]},
        ],
        "generated_from": generated_from,
    }


async def boom_generate(**kwargs):
    """A generator that always fails — to prove the bank fallback path."""
    raise RuntimeError("model unavailable")


def main():
    ok = True
    scenarios = store_mod.Store().scenarios()  # real seed bank (read-only)

    # --- played_scenario_ids reads the history ---
    profile = {"history": [{"scenario_id": "seed-01"}, {"scenario_id": "seed-02"}]}
    ok = check(ok, "played_scenario_ids collects from history",
               gm.played_scenario_ids(profile) == {"seed-01", "seed-02"})

    # --- choose_scenario: prefers unplayed at the learner's level ---
    pick = gm.choose_scenario(scenarios, "developing", set())
    ok = check(ok, "picks an unplayed scenario at level",
               pick["level"] == "developing")
    pick2 = gm.choose_scenario(scenarios, "developing", {pick["scenario_id"]})
    ok = check(ok, "skips an already-played scenario",
               pick2["scenario_id"] != pick["scenario_id"]
               and pick2["level"] == "developing")

    # --- choose_scenario: degrades when a tier has no seeds (needs_support) ---
    no_seeds = gm.choose_scenario(scenarios, "needs_support", set())
    ok = check(ok, "falls back to fresh content when tier is empty",
               no_seeds is not None)

    # --- choose_scenario: replays rather than crashing once all are played ---
    everything = {s["scenario_id"] for s in scenarios}
    ok = check(ok, "replays first scenario when all played",
               gm.choose_scenario(scenarios, "developing", everything) is not None)

    # --- build_session matches the record_session contract ---
    seed01 = next(s for s in scenarios if s["scenario_id"] == "seed-01")
    decisions = [{"point_id": "dp1", "choice": "x"}]
    verdict = {"scores": {d: 2 for d in gm.DIMENSIONS}, "feedback": "fb"}
    sess = gm.build_session(seed01, decisions, verdict)
    ok = check(ok, "session carries scenario identity + decisions + scores",
               sess["scenario_id"] == "seed-01"
               and sess["decisions"] == decisions
               and set(sess["scores"]) == set(gm.DIMENSIONS))
    ok = check(ok, "session does NOT set derived/owned fields",
               not ({"total", "band", "session_id", "played_at"} & set(sess)))

    # --- collect_decisions walks every point and tags answers by point_id ---
    out = []
    answers = [f"answer {i}" for i in range(len(seed01["decision_points"]))]
    collected = gm.collect_decisions(
        seed01, input_fn=fake_input(answers), output_fn=out.append)
    ok = check(ok, "collects one answer per decision point",
               len(collected) == len(seed01["decision_points"]))
    ok = check(ok, "answers are tagged with the right point_id",
               collected[0]["point_id"] == seed01["decision_points"][0]["id"]
               and collected[0]["choice"] == "answer 0")
    ok = check(ok, "narration includes the situation",
               any(seed01["situation"] in line for line in out))

    # --- next_scenario falls back to the bank when generation fails ---
    with tempfile.TemporaryDirectory() as tmp:
        store = store_mod.Store(data_dir=tmp)
        store.create_learner("t0", "Faller")
        out0 = []
        fallback = asyncio.run(gm.next_scenario(
            store, store.load("t0"), generate=boom_generate, output_fn=out0.append))
        ok = check(ok, "falls back to a seed scenario when generation fails",
                   fallback is not None and fallback["source"] == "seed")
        ok = check(ok, "fallback tells the learner what happened",
                   any("Falling back" in line for line in out0))

    # --- play_one end-to-end through a TEMP store with BOTH subagents faked ---
    with tempfile.TemporaryDirectory() as tmp:
        store = store_mod.Store(data_dir=tmp)  # real seed bank, temp learners dir
        store.create_learner("t1", "Tester")
        out2 = []
        profile = asyncio.run(gm.play_one(
            store, "t1",
            input_fn=fake_input(["a", "b", "c"]),
            output_fn=out2.append,
            evaluate=fake_evaluate,
            generate=fake_generate))
        ok = check(ok, "play_one records exactly one session",
                   len(profile["history"]) == 1)
        last = profile["history"][-1]
        ok = check(ok, "the session played the GENERATED scenario, not a seed",
                   last["scenario_id"].startswith("gen-")
                   and last["scenario_title"].startswith("Generated dilemma"))
        ok = check(ok, "derive filled total/band from the fake scores",
                   last["total"] == 8 and last["band"] == "developing")
        ok = check(ok, "play_one reloads from disk (persisted)",
                   store.load("t1")["history"][0]["total"] == 8)

    if ok:
        print("\nPASS - game master selects, collects, and commits correctly.")
        sys.exit(0)
    print("\nFAIL - see above.")
    sys.exit(1)


if __name__ == "__main__":
    main()
