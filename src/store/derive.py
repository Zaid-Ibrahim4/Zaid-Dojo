from __future__ import annotations

DIMENSIONS = ("compliance", "risk_awareness", "practicality", "justification")

LEVELS = ("needs_support", "developing", "strong")
DEFAULT_LEVEL = "developing"

# Strength / weakness thresholds on a dimension's 0-3 average.
STRENGTH_AT = 2.5   
WEAKNESS_AT = 1.5 


def score_total(scores: dict) -> int:
    """Sum the four dimension sub-scores -> 0..12."""
    return sum(scores[d] for d in DIMENSIONS)


def band_for_total(total: int) -> str:
    """Map a 0-12 total onto a rubric band."""
    if total >= 10:
        return "strong"
    if total >= 6:
        return "developing"
    return "needs_support"


def compute_skills(sessions: list) -> dict:
    """Average each dimension across all sessions, keeping the sample count.

    This is the bridge from per-session scores (source) to a per-learner
    picture (derived). The count tells you how much evidence each average rests on.
    """
    skills = {}
    for d in DIMENSIONS:
        values = [s["scores"][d] for s in sessions]
        if values:
            skills[d] = {"avg": round(sum(values) / len(values), 2), "count": len(values)}
        else:
            skills[d] = {"avg": 0.0, "count": 0}
    return skills


def strengths_and_weaknesses(skills: dict):
    """Split dimensions into strengths / weaknesses by threshold.

    Listed in canonical DIMENSIONS order so the result is deterministic.
    """
    strengths = [d for d in DIMENSIONS
                 if skills[d]["count"] and skills[d]["avg"] >= STRENGTH_AT]
    weaknesses = [d for d in DIMENSIONS
                  if skills[d]["count"] and skills[d]["avg"] <= WEAKNESS_AT]
    return strengths, weaknesses


def apply_band_to_level(level: str, band: str) -> str:
    """One routing step: a band nudges the difficulty tier up, down, or not."""
    i = LEVELS.index(level)
    if band == "strong":
        i = min(i + 1, len(LEVELS) - 1)  
    elif band == "needs_support":
        i = max(i - 1, 0)                
    return LEVELS[i]


def compute_level(sessions: list, start: str = DEFAULT_LEVEL) -> str:
    level = start
    for s in sorted(sessions, key=lambda s: s["played_at"]):
        level = apply_band_to_level(level, s["band"])
    return level


def build_resume(level: str, weaknesses: list) -> dict:
    if weaknesses:
        pretty = " and ".join(w.replace("_", " ") for w in weaknesses)
        note = f"Drill {pretty} at a {level.replace('_', ' ')}-level scenario."
    else:
        note = f"Keep building at a {level.replace('_', ' ')}-level scenario."
    return {"next_level": level, "focus": list(weaknesses), "note": note}


def recompute_derived(profile: dict) -> dict:
    sessions = profile.get("history", [])

    rebuilt_sessions = []
    for s in sessions:
        total = score_total(s["scores"])
        rebuilt_sessions.append({**s, "total": total, "band": band_for_total(total)})

    skills = compute_skills(rebuilt_sessions)
    strengths, weaknesses = strengths_and_weaknesses(skills)
    level = compute_level(rebuilt_sessions)
    resume = build_resume(level, weaknesses)

    return {
        **profile,
        "history": rebuilt_sessions,
        "skills": skills,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "level": level,
        "resume": resume,
    }
