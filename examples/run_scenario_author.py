"""Live smoke run for the scenario author subagent.

This one DOES call the model, so it spends a real subscription request. Run it
after you've signed in:  `claude`  then  `/login`  (never set ANTHROPIC_API_KEY).

    python examples/run_scenario_author.py

It shows the new half of the loop on its own:
  1. load a learner through the Store (or create a demo one)
  2. read their resume -> next_level + focus (what derive computed they're weak on)
  3. ask the author subagent to WRITE a fresh scenario aimed at that
  4. print it, having passed `validate_scenario` (so we know it fits the schema)

The full loop (author -> play -> evaluator -> store) is what `python src/main.py`
runs; this isolates the generation step so you can read what the model produced.
"""
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "agents"))
sys.path.insert(0, os.path.join(ROOT, "src", "store"))

import scenario_author  # noqa: E402
import game_master as gm  # noqa: E402  (for next_scenario_id / played_titles)
import store as store_mod  # noqa: E402


async def main():
    store = store_mod.Store()

    # A returning learner with a known weak spot makes the targeting visible.
    # (If you've run run_evaluator.py, 'eval-demo' already exists with history.)
    learner_id = "eval-demo"
    profile = store.get_or_create_learner(learner_id, "Evaluator Demo")
    resume = profile["resume"]

    print(f"Learner '{learner_id}' resume:")
    print(f"  next_level : {resume['next_level']}")
    print(f"  focus      : {resume['focus'] or '(none yet)'}")
    print(f"  note       : {resume['note']}\n")

    print("Writing a fresh scenario with the author subagent (this calls the model)...\n")
    scenario = await scenario_author.generate(
        level=resume["next_level"],
        focus=resume["focus"],
        scenario_id=gm.next_scenario_id(profile),
        generated_from={"learner_id": learner_id},
        avoid_titles=gm.played_titles(profile),
    )

    print(f"=== {scenario['title']}  [{scenario['level']}]  (id {scenario['scenario_id']}) ===")
    print(f"topic: {scenario['topic']}")
    print(f"\n{scenario['situation']}\n")
    for i, dp in enumerate(scenario["decision_points"], start=1):
        dims = ", ".join(dp["dimensions"]) or "(unspecified)"
        print(f"Decision {i}: {dp['prompt']}")
        print(f"   good move : {dp['good_move']}")
        print(f"   tests     : {dims}\n")

    print(f"source={scenario['source']!r}, schema_version={scenario['schema_version']} "
          f"-- validated against the Scenario schema. It's ready to hand to the "
          f"evaluator exactly like a seed.")


if __name__ == "__main__":
    asyncio.run(main())
