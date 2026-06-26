"""Check the scenario author's PURE helpers -- no model call, no network.

The model call itself (`generate`) is exercised by hand via
examples/run_scenario_author.py once you're logged in, because it costs a real
subscription request and is non-deterministic. What we pin down here is the logic
around it: that the prompt carries the request, that we can recover JSON from a
messy reply, and -- the important one -- that `validate_scenario` accepts a good
scenario and rejects every shape that would break the game master downstream.

Run it directly:  python tests/test_scenario_author.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.join(HERE, "..", "src", "agents")
sys.path.insert(0, AGENTS)
import scenario_author as author  # noqa: E402  (import after sys.path tweak)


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


def good_obj():
    """A well-formed model reply (what the author should produce)."""
    return {
        "title": "The vendor model audit",
        "level": "developing",
        "topic": "vendor_due_diligence",
        "situation": "A team wants to buy an AI vendor tool that processes employee data.",
        "decision_points": [
            {"prompt": "What do you check before signing?",
             "good_move": "Run a data-protection due-diligence / DPIA on the vendor.",
             "dimensions": ["compliance", "risk_awareness"]},
            {"prompt": "How do you justify the lawful basis?",
             "good_move": "Document a lawful basis and why the processing is necessary.",
             "dimensions": ["justification"]},
        ],
    }


def main():
    ok = True

    # --- build_author_prompt carries the request ---
    prompt = author.build_author_prompt("strong", ["compliance", "justification"],
                                        avoid_titles=["Shadow AI"])
    ok = check(ok, "prompt states the target level", "strong scenario" in prompt)
    ok = check(ok, "prompt names the focus dimensions",
               "compliance" in prompt and "justification" in prompt)
    ok = check(ok, "prompt lists titles to avoid", "Shadow AI" in prompt)
    no_focus = author.build_author_prompt("developing", [])
    ok = check(ok, "empty focus asks for balanced coverage",
               "spread the four" in no_focus)

    # --- parse_scenario handles plain / fenced / chatty replies ---
    import json
    raw = json.dumps(good_obj())
    ok = check(ok, "parse plain JSON",
               author.parse_scenario(raw)["title"] == good_obj()["title"])
    ok = check(ok, "parse fenced JSON",
               author.parse_scenario("```json\n" + raw + "\n```")["level"] == "developing")
    ok = check(ok, "parse JSON wrapped in prose",
               author.parse_scenario("Here you go:\n" + raw + "\nEnjoy!")["topic"]
               == "vendor_due_diligence")

    # --- validate_scenario accepts a good scenario and stamps identity ---
    s = author.validate_scenario(good_obj(), scenario_id="gen-x-1",
                                 generated_from={"learner_id": "x"},
                                 expected_level="developing")
    ok = check(ok, "validate sets system-owned identity fields",
               s["scenario_id"] == "gen-x-1" and s["source"] == "generated"
               and s["schema_version"] == author.SCHEMA_VERSION
               and s["generated_from"] == {"learner_id": "x"})
    ok = check(ok, "validate re-numbers decision-point ids dp1..dpN",
               [dp["id"] for dp in s["decision_points"]] == ["dp1", "dp2"])
    ok = check(ok, "validated shape has everything the game master needs",
               {"title", "level", "situation", "decision_points"} <= set(s)
               and all({"id", "prompt", "good_move", "dimensions"} <= set(dp)
                       for dp in s["decision_points"]))

    # --- validate_scenario keeps only real rubric dimensions ---
    dirty = good_obj()
    dirty["decision_points"][0]["dimensions"] = ["compliance", "made_up", "risk_awareness"]
    s2 = author.validate_scenario(dirty, scenario_id="gen-x-1")
    ok = check(ok, "validate drops unknown dimensions",
               s2["decision_points"][0]["dimensions"] == ["compliance", "risk_awareness"])

    # --- validate_scenario rejects every shape that breaks downstream ---
    def without(key):
        o = good_obj(); o.pop(key); return o

    ok = expect_raises(ok, "reject non-dict",
                       lambda: author.validate_scenario([], scenario_id="g"))
    ok = expect_raises(ok, "reject missing title",
                       lambda: author.validate_scenario(without("title"), scenario_id="g"))
    ok = expect_raises(ok, "reject missing situation",
                       lambda: author.validate_scenario(without("situation"), scenario_id="g"))
    ok = expect_raises(ok, "reject bad level",
                       lambda: author.validate_scenario({**good_obj(), "level": "expert"},
                                                        scenario_id="g"))
    ok = expect_raises(ok, "reject level mismatch vs requested",
                       lambda: author.validate_scenario(good_obj(), scenario_id="g",
                                                        expected_level="strong"))
    ok = expect_raises(ok, "reject empty decision_points",
                       lambda: author.validate_scenario({**good_obj(), "decision_points": []},
                                                        scenario_id="g"))
    ok = expect_raises(ok, "reject decision_points not a list",
                       lambda: author.validate_scenario({**good_obj(), "decision_points": "nope"},
                                                        scenario_id="g"))
    too_many = {**good_obj(),
                "decision_points": good_obj()["decision_points"] * 3}  # 6 > MAX
    ok = expect_raises(ok, "reject too many decision points",
                       lambda: author.validate_scenario(too_many, scenario_id="g"))
    bad_dp = good_obj()
    bad_dp["decision_points"][0] = {"prompt": "q", "dimensions": []}  # no good_move
    ok = expect_raises(ok, "reject decision point missing good_move",
                       lambda: author.validate_scenario(bad_dp, scenario_id="g"))

    if ok:
        print("\nPASS - author builds prompts, parses replies, and enforces the schema.")
        sys.exit(0)
    print("\nFAIL - see above.")
    sys.exit(1)


if __name__ == "__main__":
    main()
