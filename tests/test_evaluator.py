"""Check the evaluator's PURE helpers -- no model call, no network.

The model call itself (`evaluate`) is exercised by hand via
examples/run_evaluator.py once you're logged in, because it costs a real
subscription request and is non-deterministic. What we CAN pin down here is the
logic around it: that the prompt carries the right content, that we can recover
JSON from a messy reply, and that validation accepts good verdicts and rejects
broken ones.

Run it directly:  python tests/test_evaluator.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.join(HERE, "..", "src", "agents")
STORE = os.path.join(HERE, "..", "src", "store")
SEED = os.path.join(STORE, "seed_scenarios.json")

sys.path.insert(0, AGENTS)
import evaluator  # noqa: E402  (import after sys.path tweak on purpose)


def load_seed_one():
    with open(SEED, encoding="utf-8") as f:
        return json.load(f)[0]  # seed-01, "The AI hiring tool"


def check(ok, name, cond):
    print(f"  {'OK  ' if cond else 'FAIL'}  {name}")
    return ok and cond


def expect_raises(ok, name, fn):
    try:
        fn()
        print(f"  FAIL  {name} (expected ValueError, none raised)")
        return False
    except ValueError:
        print(f"  OK    {name}")
        return ok


def main():
    ok = True
    scenario = load_seed_one()
    decisions = [
        {"point_id": "dp1", "choice": "require human review of rejections"},
        {"point_id": "dp2", "choice": "tell candidates AI screening is used"},
        {"point_id": "dp3", "choice": "run a bias assessment before launch"},
    ]

    # --- build_eval_prompt carries the right content ---
    prompt = evaluator.build_eval_prompt(scenario, decisions)
    ok = check(ok, "prompt includes the situation",
               scenario["situation"] in prompt)
    ok = check(ok, "prompt includes each good_move anchor",
               all(dp["good_move"] in prompt for dp in scenario["decision_points"]))
    ok = check(ok, "prompt includes the learner's answers",
               "require human review of rejections" in prompt)
    ok = check(ok, "prompt names a missing answer",
               "(no answer given)" in evaluator.build_eval_prompt(scenario, []))

    # --- parse_evaluation handles plain / fenced / chatty replies ---
    good = '{"scores": {"compliance": 3, "risk_awareness": 2, "practicality": 2, "justification": 1}, "feedback": "ok"}'
    ok = check(ok, "parse plain JSON",
               evaluator.parse_evaluation(good)["scores"]["compliance"] == 3)
    fenced = "```json\n" + good + "\n```"
    ok = check(ok, "parse fenced JSON",
               evaluator.parse_evaluation(fenced)["scores"]["risk_awareness"] == 2)
    chatty = "Here is my assessment:\n" + good + "\nHope that helps!"
    ok = check(ok, "parse JSON wrapped in prose",
               evaluator.parse_evaluation(chatty)["feedback"] == "ok")

    # --- validate_evaluation accepts good, normalises, rejects broken ---
    v = evaluator.validate_evaluation(json.loads(good))
    ok = check(ok, "validate keeps the four scores",
               set(v["scores"]) == set(evaluator.DIMENSIONS))
    ok = check(ok, "validate coerces numeric strings",
               evaluator.validate_evaluation(
                   {"scores": {"compliance": "2", "risk_awareness": 2,
                               "practicality": 2, "justification": 2}}
               )["scores"]["compliance"] == 2)

    ok = expect_raises(ok, "reject missing dimension",
                       lambda: evaluator.validate_evaluation(
                           {"scores": {"compliance": 2, "risk_awareness": 2,
                                       "practicality": 2}}))
    ok = expect_raises(ok, "reject out-of-range score",
                       lambda: evaluator.validate_evaluation(
                           {"scores": {"compliance": 5, "risk_awareness": 2,
                                       "practicality": 2, "justification": 2}}))
    ok = expect_raises(ok, "reject non-numeric score",
                       lambda: evaluator.validate_evaluation(
                           {"scores": {"compliance": "high", "risk_awareness": 2,
                                       "practicality": 2, "justification": 2}}))

    # --- the validated shape is exactly what record_session expects ---
    ok = check(ok, "output shape matches record_session contract",
               set(v) == {"scores", "feedback"})

    if ok:
        print("\nPASS - evaluator's pure logic builds, parses, and validates correctly.")
        sys.exit(0)
    print("\nFAIL - see above.")
    sys.exit(1)


if __name__ == "__main__":
    main()
