"""Scenario author subagent — generates a fresh training scenario on demand.

This is Dojo's *second* subagent. Where the evaluator turns answers into scores,
the author turns a learner's profile into a brand-new scenario: given a target
difficulty `level` and the `focus` dimensions the learner is weakest on, it writes
a realistic governance dilemma with 2-3 decision points, each carrying a
`good_move` anchor for the evaluator to score against later.

It is the same four-step contract the evaluator uses -- instruct -> JSON ->
parse -> validate -- but the validation does more work here: the evaluator only
had to guard four integers, whereas a scenario is a whole nested structure, and a
malformed one would break the game master's collect/score loop downstream. So
`validate_scenario` enforces the Scenario schema (see src/store/SCHEMA.md) before
the data is allowed anywhere near the rest of the system.

Like the evaluator it runs on the **Claude Agent SDK** (`claude_agent_sdk`),
which authenticates through the Claude Code subscription login -- NOT an API key.
Never set ANTHROPIC_API_KEY; sign in once with `claude` then `/login`.

Split the same way as the evaluator and the store:
  - PURE, network-free helpers (`build_author_prompt`, `parse_scenario`,
    `validate_scenario`) -- unit-testable without ever calling the model.
  - ONE effectful coroutine (`generate`) that actually runs the model.

The model only ever supplies CONTENT (title, situation, decision points). We own
the IDENTITY fields -- `scenario_id`, `source`, `schema_version`, `generated_from`
and the decision-point ids -- exactly like the store owns `session_id` and derive
owns `total`/`band`. The model can write the story; it can't pick our keys.
"""
from __future__ import annotations

import json
import os
import re
import sys

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    TextBlock,
    query,
)

_HERE = os.path.dirname(os.path.abspath(__file__))           # .../src/agents
_STORE = os.path.join(os.path.dirname(_HERE), "store")       # .../src/store
if _STORE not in sys.path:
    sys.path.insert(0, _STORE)
import derive  # noqa: E402  (import after sys.path tweak, on purpose)

DIMENSIONS = derive.DIMENSIONS  
LEVELS = derive.LEVELS          

SCHEMA_VERSION = 1
MIN_DECISION_POINTS = 2
MAX_DECISION_POINTS = 4


# --------------------------------------------------------------------------- #
# The author's brief (system prompt)
# --------------------------------------------------------------------------- #

SYSTEM_PROMPT = """\
You are a scenario author for an AI-governance training simulator. You write \
short, realistic workplace situations in which a learner must make governance \
decisions about data protection, AI law, risk, and ethics.

Write exactly ONE scenario at the requested difficulty level, shaped so it drills \
the requested focus dimensions -- those are the areas the learner is weakest on.

Difficulty levels:
- needs_support : a clear-cut situation with one obvious governance issue.
- developing    : a realistic situation with a couple of competing concerns.
- strong        : a nuanced situation with real trade-offs and no perfectly clean answer.

A scenario has 2 to 4 decision points. Each decision point is an open question put \
to the learner, plus a "good_move": one concrete, correct sentence describing what \
a strong answer contains. The good_move is the anchor the evaluator will grade \
against, so it must be specific and actually right -- not vague. Tag each decision \
point with the rubric dimensions it most tests, drawn ONLY from this set:
compliance, risk_awareness, practicality, justification.

Return ONLY a JSON object, no markdown, no prose around it, in EXACTLY this shape:
{"title": "<short title>", "level": "<the requested level>", \
"topic": "<short_snake_case_subject_tag>", \
"situation": "<2-4 sentences setting up the dilemma>", \
"decision_points": [{"prompt": "<the question to the learner>", \
"good_move": "<one concrete correct sentence>", "dimensions": ["<axis>", ...]}, ...]}

Do NOT include scenario_id, source, schema_version, or generated_from -- the system \
assigns those. Keep the situation realistic and solvable, and do not reuse any \
scenario titles listed as already played."""

#HELPERS

def build_author_prompt(level: str, focus: list,
                        avoid_titles: list | None = None) -> str:
    """Render the generation request into one prompt string.

    `level` is the target difficulty (from `resume.next_level`); `focus` is the
    learner's weak dimensions (from `resume.focus`). When focus is empty (a new
    or well-rounded learner) we ask for balanced coverage instead. `avoid_titles`
    are scenarios the learner has already seen, so we don't regenerate them.
    """
    lines = [f"Write a {level} scenario."]

    if focus:
        pretty = ", ".join(f.replace("_", " ") for f in focus)
        lines.append(
            f"The learner is weakest on: {pretty}. Make sure at least one "
            f"decision point really tests each of those.")
    else:
        lines.append(
            "The learner has no single weak area; spread the four rubric "
            "dimensions across the decision points.")

    if avoid_titles:
        joined = "; ".join(t for t in avoid_titles if t)
        if joined:
            lines.append(f"Do NOT reuse or closely echo these already-played "
                         f"scenarios: {joined}.")

    lines.append("Return only the JSON object.")
    return "\n".join(lines)


def parse_scenario(text: str) -> dict:
    """Pull the JSON scenario out of the model's reply.

    Identical recovery strategy to the evaluator's `parse_evaluation`: strip a
    ```json fence if present, try a straight parse, then fall back to grabbing
    the outermost {...} block so one chatty sentence can't crash the pipeline.
    (If a third model-calling agent ever appears, this and the SDK round-trip in
    `generate` are the two bits worth factoring into a shared helper.)
    """
    text = text.strip()

    fence = re.match(r"^```[a-zA-Z]*\s*(.*?)\s*```$", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start:end + 1])

    raise ValueError(f"could not find JSON in author reply: {text[:200]!r}")


def _clean_str(obj: dict, key: str) -> str:
    """Require a non-empty string field, returning it stripped."""
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"scenario field '{key}' must be a non-empty string: {val!r}")
    return val.strip()


def _clean_dimensions(raw) -> list:
    """Keep only valid rubric axes, in canonical order, no duplicates.

    We're lenient here on purpose: a stray or misspelled dimension is dropped
    rather than failing the whole scenario, because `dimensions` is an optional
    targeting hint (the evaluator scores the same four axes regardless).
    """
    if not isinstance(raw, list):
        return []
    present = {d for d in raw if d in DIMENSIONS}
    return [d for d in DIMENSIONS if d in present]


def validate_scenario(obj: dict, *, scenario_id: str,
                      generated_from: dict | None = None,
                      expected_level: str | None = None) -> dict:
    """Check a generated scenario against the Scenario schema and normalise it.

    This is the contract guard. It raises ValueError on anything that would break
    the game master downstream, and it stamps the system-owned identity fields so
    the model's content can never set our keys. Returns a clean Scenario dict
    ready for `collect_decisions` / the evaluator / `build_session`.
    """
    if not isinstance(obj, dict):
        raise ValueError(f"scenario must be a JSON object, got {type(obj).__name__}")

    title = _clean_str(obj, "title")
    situation = _clean_str(obj, "situation")

    level = obj.get("level")
    if level not in LEVELS:
        raise ValueError(f"scenario level must be one of {LEVELS}, got {level!r}")
    if expected_level is not None and level != expected_level:
        raise ValueError(
            f"scenario level {level!r} does not match requested {expected_level!r}")

    raw_points = obj.get("decision_points")
    if not isinstance(raw_points, list) or not raw_points:
        raise ValueError("scenario must have a non-empty 'decision_points' list")
    if not MIN_DECISION_POINTS <= len(raw_points) <= MAX_DECISION_POINTS:
        raise ValueError(
            f"scenario must have {MIN_DECISION_POINTS}-{MAX_DECISION_POINTS} "
            f"decision points, got {len(raw_points)}")

    decision_points = []
    for i, dp in enumerate(raw_points, start=1):
        if not isinstance(dp, dict):
            raise ValueError(f"decision point {i} must be an object: {dp!r}")
        decision_points.append({
            "id": f"dp{i}",
            "prompt": _clean_str(dp, "prompt"),
            "good_move": _clean_str(dp, "good_move"),
            "dimensions": _clean_dimensions(dp.get("dimensions")),
        })

    topic = obj.get("topic")
    topic = topic.strip() if isinstance(topic, str) and topic.strip() else None

    return {
        "schema_version": SCHEMA_VERSION,
        "scenario_id": scenario_id,
        "title": title,
        "source": "generated",
        "level": level,
        "topic": topic,
        "situation": situation,
        "decision_points": decision_points,
        "generated_from": generated_from,
    }


async def generate(*, level: str, focus: list, scenario_id: str,
                   generated_from: dict | None = None,
                   avoid_titles: list | None = None,
                   model: str | None = None,
                   effort: str | None = "medium") -> dict:
    """Author one scenario at `level`, targeting the `focus` dimensions.

    Returns a validated Scenario dict (`source="generated"`). `effort` defaults
    to "medium" -- a notch above the evaluator's "low", because writing a
    coherent, correct dilemma is more open-ended than scoring against a fixed
    rubric. No tools (`allowed_tools=[]`) and `max_turns=1`, so the author writes
    once and replies -- it can't loop or touch the disk.
    """
    prompt = build_author_prompt(level, focus, avoid_titles=avoid_titles)

    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        allowed_tools=[],     
        max_turns=1,         
        model=model,
        **({"effort": effort} if effort else {}),
    )

    chunks: list[str] = []
    result_text: str | None = None

    async for message in query(prompt=prompt, options=options):
        if isinstance(message, AssistantMessage):
            if message.error:
                raise RuntimeError(_explain_agent_error(message.error))
            for block in message.content:
                if isinstance(block, TextBlock):
                    chunks.append(block.text)
        elif isinstance(message, ResultMessage):
            if message.is_error:
                raise RuntimeError(
                    f"author run failed ({message.subtype}): "
                    f"{message.errors or message.result}")
            result_text = message.result 

    text = result_text if result_text else "".join(chunks)
    if not text.strip():
        raise RuntimeError("author returned no text (is the model logged in?)")

    return validate_scenario(
        parse_scenario(text),
        scenario_id=scenario_id,
        generated_from=generated_from,
        expected_level=level,
    )


def _explain_agent_error(error: str) -> str:
    """Turn an SDK error code into an actionable message for Zaid."""
    if error == "authentication_failed":
        return ("Claude Agent SDK could not authenticate. Run `claude` then "
                "`/login` to sign in with your Netveva subscription. Do NOT set "
                "ANTHROPIC_API_KEY.")
    if error == "billing_error":
        return ("Billing error from the Agent SDK -- this usually means an API "
                "key is in play instead of the subscription. Unset "
                "ANTHROPIC_API_KEY and use `claude` + `/login`.")
    return f"author model error: {error}"
