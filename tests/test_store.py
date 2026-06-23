"""Check the Store I/O layer end to end, on a throwaway data dir.

The headline test: take the SOURCE data from the committed sample (its three
sessions' scores etc.), replay them through a brand-new Store, and prove the
profile we get back has the same DERIVED fields the sample committed. That ties
the disk layer to the fixed-point property `test_derive.py` proves for the brain:
source in -> same derived out, whether or not the disk was involved.

Run it directly:  python tests/test_store.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(HERE, "..", "src", "store")
SAMPLE = os.path.join(STORE, "sample_learner.v1.json")
SEED = os.path.join(STORE, "seed_scenarios.json")

sys.path.insert(0, STORE)
import store


def load_sample():
    with open(SAMPLE, encoding="utf-8") as f:
        return json.load(f)


def check(ok_so_far, name, expected, got):
    same = expected == got
    print(f"  {'OK  ' if same else 'FAIL'}  {name}")
    if not same:
        print(f"          expected: {expected}")
        print(f"          got:      {got}")
    return ok_so_far and same


def main():
    sample = load_sample()
    ok = True

    with tempfile.TemporaryDirectory() as tmp:
        s = store.Store(data_dir=tmp, seed_path=SEED)
        ok = check(ok, "scenario count", 5, len(s.scenarios()))
        ok = check(ok, "get_scenario title",
                   "The AI hiring tool", s.get_scenario("seed-01")["title"])
        ok = check(ok, "scenarios_for_level(strong)",
                   ["seed-03", "seed-05"],
                   [x["scenario_id"] for x in s.scenarios_for_level("strong")])

        lid = "test-001"
        prof = s.create_learner(lid, "Test Learner")
        ok = check(ok, "new learner on disk", True, s.exists(lid))
        ok = check(ok, "new learner level",
                   derive_default_level(), prof["level"])
        ok = check(ok, "new learner has no strengths/weaknesses",
                   ([], []), (prof["strengths"], prof["weaknesses"]))
        ok = check(ok, "new learner empty history", 0, len(prof["history"]))

        updated = None
        for src in sample["history"]:
            updated = s.record_session(lid, {
                "played_at": src["played_at"],
                "scenario_id": src["scenario_id"],
                "scenario_title": src["scenario_title"],
                "scenario_level": src["scenario_level"],
                "decisions": src["decisions"],
                "scores": src["scores"],
                "feedback": src["feedback"],
            })

        ok = check(ok, "skills", sample["skills"], updated["skills"])
        ok = check(ok, "strengths", sample["strengths"], updated["strengths"])
        ok = check(ok, "weaknesses", sample["weaknesses"], updated["weaknesses"])
        ok = check(ok, "level", sample["level"], updated["level"])
        ok = check(ok, "resume", sample["resume"], updated["resume"])

        ids = [h["session_id"] for h in updated["history"]]
        ok = check(ok, "auto session_ids",
                   ["test-001-s1", "test-001-s2", "test-001-s3"], ids)
        ok = check(ok, "last_seen bumped to latest session",
                   sample["history"][-1]["played_at"], updated["last_seen"])

        reloaded = s.load(lid)
        ok = check(ok, "reload round-trips", updated, reloaded)
        ok = check(ok, "list_learners", [lid], s.list_learners())

    if ok:
        print("\nPASS - the Store round-trips and rebuilds the sample's derived fields.")
        sys.exit(0)
    else:
        print("\nFAIL - see mismatches above.")
        sys.exit(1)


def derive_default_level():
    sys.path.insert(0, STORE)
    import derive
    return derive.DEFAULT_LEVEL


if __name__ == "__main__":
    main()
