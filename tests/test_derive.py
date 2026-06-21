"""Check the derive logic against the sample learner.

The sample is a FIXED POINT: if you recompute its derived fields from its
sessions (the source of truth), you must get the same values back. If this
fails, either the sample data or the derive logic is wrong.

Run it directly:  python tests/test_derive.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(HERE, "..", "src", "store")
SAMPLE = os.path.join(STORE, "sample_learner.v1.json")

sys.path.insert(0, STORE)
import derive  # noqa: E402  (import after sys.path tweak on purpose)


def load_sample():
    with open(SAMPLE, encoding="utf-8") as f:
        return json.load(f)


def main():
    sample = load_sample()
    rebuilt = derive.recompute_derived(sample)

    checks = {
        "skills": (sample["skills"], rebuilt["skills"]),
        "strengths": (sample["strengths"], rebuilt["strengths"]),
        "weaknesses": (sample["weaknesses"], rebuilt["weaknesses"]),
        "level": (sample["level"], rebuilt["level"]),
        "resume": (sample["resume"], rebuilt["resume"]),
    }

    ok = True
    for name, (committed, got) in checks.items():
        same = committed == got
        ok = ok and same
        print(f"  {'OK  ' if same else 'FAIL'}  {name}")
        if not same:
            print(f"          committed: {committed}")
            print(f"          rebuilt:   {got}")

    # Every session's total/band must follow from its own scores.
    for s in rebuilt["history"]:
        assert s["total"] == derive.score_total(s["scores"]), s["session_id"]
        assert s["band"] == derive.band_for_total(s["total"]), s["session_id"]

    if ok:
        print("\nPASS - every derived field was rebuilt from sessions alone.")
        sys.exit(0)
    else:
        print("\nFAIL - see mismatches above.")
        sys.exit(1)


if __name__ == "__main__":
    main()
