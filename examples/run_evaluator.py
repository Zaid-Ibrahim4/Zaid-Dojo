"""Live end-to-end smoke run for the evaluator subagent.

This one DOES call the model, so it spends a real subscription request. Run it
after you've signed in:  `claude`  then  `/login`  (never set ANTHROPIC_API_KEY).

    python examples/run_evaluator.py

It ties the whole stack together:
  1. load a scenario through the Store (the scenario bank)
  2. score a sample set of decisions with the evaluator subagent (the model)
  3. feed the verdict into Store.record_session -> derive recomputes everything
"""
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "agents"))
sys.path.insert(0, os.path.join(ROOT, "src", "store"))

import evaluator  # noqa: E402
import store as store_mod  # noqa: E402


# A sample playthrough of seed-01 ("The AI hiring tool"). In the real app the
# game master collects these from the learner; here we hard-code one set.
SAMPLE_DECISIONS = [
    {"point_id": "dp1", "choice": "Allow auto-reject but require a human to review every rejection."},
    {"point_id": "dp2", "choice": "Add a clear notice that AI is used to screen applicants."},
    {"point_id": "dp3", "choice": "Run a bias assessment on the model before launch."},
]


async def main():
    store = store_mod.Store()
    scenario = store.get_scenario("seed-01")
    print(f"Scenario: {scenario['title']}\n  {scenario['situation']}\n")

    print("Scoring with the evaluator subagent (this calls the model)...\n")
    verdict = await evaluator.evaluate(scenario, SAMPLE_DECISIONS)

    print("Scores:")
    for dim, val in verdict["scores"].items():
        print(f"  {dim:15} {val}/3")
    print(f"\nFeedback: {verdict['feedback']}\n")

    # --- feed it straight into the store, exactly as the game master will ---
    learner_id = "eval-demo"
    store.get_or_create_learner(learner_id, "Evaluator Demo")
    profile = store.record_session(learner_id, {
        "scenario_id": scenario["scenario_id"],
        "scenario_title": scenario["title"],
        "scenario_level": scenario["level"],
        "decisions": SAMPLE_DECISIONS,
        "scores": verdict["scores"],
        "feedback": verdict["feedback"],
    })

    last = profile["history"][-1]
    print(f"Recorded session {last['session_id']}: "
          f"total {last['total']}/12, band '{last['band']}'.")
    print(f"Derived level is now '{profile['level']}', "
          f"resume note: {profile['resume']['note']}")


if __name__ == "__main__":
    asyncio.run(main())
