"""Game master — the agent that runs a Dojo training session.

This is the *orchestrator* of Dojo's agent system. It owns the whole loop and
coordinates two narrow subagents: it figures out who the learner is, asks the
**scenario_author** subagent to write a fresh scenario aimed at their weak spots,
walks them through the decision points, hands the answers to the **evaluator**
subagent for scoring, and commits the result through the store.

By design the game master itself is **plain Python**, not a third LLM. The only
model calls in a session happen *inside* the two subagents (author, then
evaluator). Keeping the orchestration in ordinary code means you can SEE the
agent/subagent hand-offs, and almost all of it is unit-testable without spending
a request -- the two model calls are both injected, so a test swaps in fakes.

Same pure/effectful discipline as the rest of the codebase:
  - PURE helpers (`played_scenario_ids`, `choose_scenario`, `build_session`,
    `format_situation`, `format_result`) -- no I/O, no model, fully testable.
  - EFFECTFUL bits (`collect_decisions`, `play_one`, `main`) -- they read input,
    print, call the evaluator subagent, and write through the store. I/O is
    injected (`input_fn`/`output_fn`/`evaluate`) so even these can be driven by
    fakes in a test.

The session record this produces is exactly what `Store.record_session`
consumes -- the same contract `run_evaluator.py` already exercised.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timezone

# (for the evaluator subagent) and the store dir (for Store + derive).
_HERE = os.path.dirname(os.path.abspath(__file__))           
_STORE = os.path.join(os.path.dirname(_HERE), "store")  
for _p in (_HERE, _STORE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import evaluator                      # noqa: E402  the scoring subagent
import scenario_author                # noqa: E402  the generation subagent
import store as store_mod             # noqa: E402  persistence + scenario bank
import derive                         # noqa: E402  single source of DIMENSIONS

DIMENSIONS = derive.DIMENSIONS


# HELPERS

def played_scenario_ids(profile: dict) -> set:
    """The scenario_ids this learner has already played, from their history."""
    return {s.get("scenario_id") for s in profile.get("history", [])}


def played_titles(profile: dict) -> list:
    """Titles this learner has already seen — passed to the author so it doesn't
    regenerate the same dilemma twice. (Sessions snapshot the title, so this
    works for generated scenarios too, which never enter the seed bank.)"""
    return [s.get("scenario_title") for s in profile.get("history", [])
            if s.get("scenario_title")]


def next_scenario_id(profile: dict) -> str:
    """A unique id for the next generated scenario for this learner.

    The `gen-` prefix means it can never collide with a seed (`seed-NN`), and
    keying it to the learner + their session count keeps it stable and readable.
    """
    n = len(profile.get("history", [])) + 1
    return f"gen-{profile['learner_id']}-{n}"


def choose_scenario(scenarios: list, level: str, played_ids: set) -> dict | None:
    """Pick the next scenario for a learner sitting at `level`.

    Preference order, most to least desirable:
      1. an UNPLAYED scenario at the learner's level,
      2. an UNPLAYED scenario anywhere in the bank (covers the case where a
         tier has no seeds yet -- e.g. `needs_support` -- so we degrade to fresh
         content instead of crashing),
      3. fall back to replaying the first scenario in the bank.

    Selection is deterministic (first match in bank order) so it's testable;
    swapping in randomness later is a one-line change here and nowhere else.
    """
    at_level = [s for s in scenarios if s.get("level") == level]
    for pool in (at_level, scenarios):
        for s in pool:
            if s.get("scenario_id") not in played_ids:
                return s
    return scenarios[0] if scenarios else None


def build_session(scenario: dict, decisions: list, verdict: dict) -> dict:
    """Assemble the session record `Store.record_session` expects.

    We carry the scenario's identity + the raw decisions for the audit trail,
    and the evaluator's `scores`/`feedback` as the source of truth. We do NOT
    set total/band/session_id/played_at -- derive and the store own those.
    """
    return {
        "scenario_id": scenario["scenario_id"],
        "scenario_title": scenario["title"],
        "scenario_level": scenario["level"],
        "decisions": decisions,
        "scores": verdict["scores"],
        "feedback": verdict["feedback"],
    }


def format_situation(scenario: dict) -> str:
    """The opening narration shown before the decision points."""
    return (f"\n=== {scenario['title']}  [{scenario['level']}] ===\n"
            f"{scenario['situation']}")


def format_result(verdict: dict, session: dict, profile: dict) -> str:
    """The scorecard shown after a scenario is committed."""
    lines = ["\n--- Result ---"]
    for dim in DIMENSIONS:
        lines.append(f"  {dim:15} {verdict['scores'][dim]}/3")
    lines.append(f"  {'total':15} {session['total']}/12  ({session['band']})")
    lines.append(f"\nFeedback: {verdict['feedback']}")
    lines.append(f"\nLevel now: {profile['level']}  |  Next: {profile['resume']['note']}")
    return "\n".join(lines)

def collect_decisions(scenario: dict, *, input_fn=input, output_fn=print) -> list:
    """Narrate the scenario and gather one free-text answer per decision point.

    Returns the Session Record shape: a list of {point_id, choice}. `input_fn`
    and `output_fn` default to the real console but can be swapped for fakes.
    """
    output_fn(format_situation(scenario))
    decisions = []
    for i, dp in enumerate(scenario["decision_points"], start=1):
        output_fn(f"\nDecision {i}: {dp['prompt']}")
        answer = input_fn("Your call > ").strip()
        decisions.append({"point_id": dp["id"], "choice": answer})
    return decisions


def _now_iso() -> str:
    """Current UTC time, schema style — for a generated scenario's provenance."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


async def next_scenario(store, profile: dict, *,
                        generate=scenario_author.generate, output_fn=print) -> dict:
    """Get the scenario to play next, preferring a freshly generated one.

    This is the seam the old `choose_scenario` left open. We ask the author
    subagent to write a scenario at the learner's `resume.next_level`, targeting
    their `resume.focus` (the weak dimensions derive computed) so each round
    drills where they're weakest -- that's the persistence layer feeding back
    into the game.

    Generation is the only step here that needs the network, so we treat it as
    best-effort: if the model is unavailable (not logged in, billing, etc.) we
    degrade gracefully to the seed bank via `choose_scenario` rather than ending
    the session. `generate` is injected so a test drives this with a fake.
    """
    resume = profile["resume"]
    try:
        scenario = await generate(
            level=resume["next_level"],
            focus=resume["focus"],
            scenario_id=next_scenario_id(profile),
            generated_from={
                "learner_id": profile["learner_id"],
                "created": _now_iso(),
                "level": resume["next_level"],
                "focus": list(resume["focus"]),
            },
            avoid_titles=played_titles(profile),
        )
        output_fn("(A fresh scenario was written for you.)")
        return scenario
    except Exception as e:  # noqa: BLE001 — any failure should fall back, not crash
        output_fn(f"(Couldn't generate a scenario -- {e}\n"
                  f" Falling back to the scenario bank.)")
        return choose_scenario(store.scenarios(), resume["next_level"],
                               played_scenario_ids(profile))


async def play_one(store, learner_id: str, *,
                   input_fn=input, output_fn=print,
                   evaluate=evaluator.evaluate,
                   generate=scenario_author.generate) -> dict:
    """Run exactly one scenario for an existing learner and commit the result.

    The full agent/subagent hand-off lives here:
      load profile -> read resume -> AUTHOR SUBAGENT writes a scenario
      -> collect answers -> EVALUATOR SUBAGENT scores them
      -> store records -> derive recomputes.

    Both `evaluate` and `generate` are injected (defaulting to the real
    subagents) so a test can pass network-free stubs and still exercise the whole
    store/derive path.
    """
    profile = store.load(learner_id)
    if profile is None:
        raise KeyError(f"no learner '{learner_id}'; create them first")

    resume = profile["resume"]
    if resume["focus"]:
        focus = ", ".join(f.replace("_", " ") for f in resume["focus"])
        output_fn(f"\n(Focus this round: {focus})")

    scenario = await next_scenario(store, profile,
                                   generate=generate, output_fn=output_fn)
    if scenario is None:
        raise RuntimeError("no scenario available -- generation failed and the "
                           "bank is empty")

    decisions = collect_decisions(scenario, input_fn=input_fn, output_fn=output_fn)

    output_fn("\nScoring your decisions with the evaluator...")
    verdict = await evaluate(scenario, decisions)

    profile = store.record_session(
        learner_id, build_session(scenario, decisions, verdict))
    last = profile["history"][-1]
    output_fn(format_result(verdict, last, profile))
    return profile


async def main() -> None:
    """Console entry point: identify the learner, then loop scenarios."""
    store = store_mod.Store()
    print("=== Dojo: AI Governance Trainer ===\n")

    learner_id = input("Learner id: ").strip() or "guest"
    if store.exists(learner_id):
        profile = store.load(learner_id)
        print(f"\nWelcome back, {profile['name']}. {profile['resume']['note']}")
    else:
        name = input("Your name: ").strip() or learner_id
        profile = store.create_learner(learner_id, name)
        print(f"\nWelcome, {name}. Starting at '{profile['resume']['next_level']}'.")

    while True:
        await play_one(store, learner_id)
        if input("\nPlay another scenario? [y/N] ").strip().lower() != "y":
            break
    print("\nProgress saved. See you next session.")


if __name__ == "__main__":
    asyncio.run(main())
