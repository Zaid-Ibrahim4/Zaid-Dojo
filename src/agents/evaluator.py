"""Evaluator subagent — turns a learner's free-text decisions into scores.

This is Dojo's first agent, and it is deliberately small and single-purpose:
given a scenario and the learner's answers, return the four 0-3 rubric scores
plus a short qualitative note. Nothing else. `total` and `band` are NOT asked
for here -- the pure `derive.py` brain computes those downstream, so the model
can never poison them.

It runs on the **Claude Agent SDK** (`claude_agent_sdk`), which authenticates
through the Claude Code subscription login -- NOT an API key. Never set
ANTHROPIC_API_KEY; sign in once with `claude` then `/login`.

The module is split the same way the store is:
  - PURE, network-free helpers (`build_eval_prompt`, `parse_evaluation`,
    `validate_evaluation`) -- unit-testable without ever calling the model.
  - ONE effectful coroutine (`evaluate`) that actually runs the model.

Output contract (exactly what `Store.record_session` consumes):
    { "scores": {compliance, risk_awareness, practicality, justification},
      "feedback": "<2-3 sentence note>" }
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

_HERE = os.path.dirname(os.path.abspath(__file__))           
_STORE = os.path.join(os.path.dirname(_HERE), "store")   
if _STORE not in sys.path:
    sys.path.insert(0, _STORE)
import derive  # noqa: E402  (import after sys.path tweak, on purpose)

DIMENSIONS = derive.DIMENSIONS 

SCALE = {
    0: "absent or actively wrong",
    1: "weak / partial",
    2: "solid",
    3: "strong / exemplary",
}


SYSTEM_PROMPT = """\
You are a strict but fair examiner of AI-governance decisions. A learner has \
worked through a training scenario; your job is to score the QUALITY of their \
decisions, not their writing style.

Score each of these four dimensions on a 0-3 integer scale:
- compliance      : correctness against data-protection / AI law and policy.
- risk_awareness  : spotting the real risks and proposing mitigations.
- practicality    : whether the solution is workable and implementable.
- justification   : explaining the reasoning and the legal/ethical basis.

The 0-3 scale:
  0 = absent or actively wrong
  1 = weak / partial
  2 = solid
  3 = strong / exemplary

Score against the GOOD MOVE given for each decision point -- that is the anchor \
for what a strong answer contains. Reward answers that match or exceed it; \
penalise answers that ignore it, do the opposite, or only ban/block without a \
workable alternative.

Return ONLY a JSON object, no markdown, no prose around it, in EXACTLY this shape:
{"scores": {"compliance": <0-3>, "risk_awareness": <0-3>, "practicality": <0-3>, \
"justification": <0-3>}, "feedback": "<2-3 sentences: what was strong, what to drill next>"}

Do NOT include a total or a band -- those are computed elsewhere. Scores must be \
integers from 0 to 3. Keep feedback specific and constructive."""


#HELPERS

def build_eval_prompt(scenario: dict, decisions: list) -> str:
    """Render the scenario + the learner's answers into one prompt string.

    `decisions` is the Session Record shape: a list of {point_id, choice}.
    We walk the scenario's decision_points in order so the judge sees each
    beat next to its good_move anchor and the learner's actual answer.
    """
    by_point = {d["point_id"]: d.get("choice", "") for d in decisions}

    lines = [
        f"SCENARIO: {scenario.get('title', '(untitled)')}"
        f"  [level: {scenario.get('level', '?')}]",
        f"SITUATION: {scenario.get('situation', '')}",
        "",
        "DECISION POINTS (each with the good-move anchor and the learner's answer):",
    ]
    for i, dp in enumerate(scenario.get("decision_points", []), start=1):
        pid = dp.get("id")
        dims = ", ".join(dp.get("dimensions", [])) or "(unspecified)"
        lines += [
            "",
            f"{i}. {dp.get('prompt', '')}",
            f"   good move : {dp.get('good_move', '')}",
            f"   tests     : {dims}",
            f"   ANSWER    : {by_point.get(pid, '(no answer given)')}",
        ]
    lines += [
        "",
        "Score the four dimensions across the whole scenario and return the JSON object.",
    ]
    return "\n".join(lines)


def parse_evaluation(text: str) -> dict:
    """Pull the JSON verdict out of the model's reply.

    Models usually return clean JSON because we asked for it, but they may wrap
    it in ```json fences or add a stray sentence. We strip fences, then fall
    back to grabbing the outermost {...} block, so one chatty reply doesn't
    crash the pipeline.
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

    raise ValueError(f"could not find JSON in evaluator reply: {text[:200]!r}")


def validate_evaluation(obj: dict) -> dict:
    """Check the verdict is well-formed and normalise it to our contract.

    Guards the one thing the rest of the system depends on: four integer
    scores in 0..3. Raises ValueError with a clear message otherwise.
    """
    scores_in = obj.get("scores")
    if not isinstance(scores_in, dict):
        raise ValueError(f"evaluation missing a 'scores' object: {obj!r}")

    scores = {}
    for d in DIMENSIONS:
        if d not in scores_in:
            raise ValueError(f"scores missing dimension '{d}': {scores_in!r}")
        try:
            v = int(scores_in[d])
        except (TypeError, ValueError):
            raise ValueError(f"score for '{d}' is not an integer: {scores_in[d]!r}")
        if not 0 <= v <= 3:
            raise ValueError(f"score for '{d}' out of range 0..3: {v}")
        scores[d] = v

    feedback = obj.get("feedback", "")
    if not isinstance(feedback, str):
        feedback = str(feedback)

    return {"scores": scores, "feedback": feedback.strip()}


async def evaluate(scenario: dict, decisions: list, *,
                   model: str | None = None,
                   effort: str | None = "low") -> dict:
    """Score one playthrough. Returns {"scores": {...}, "feedback": "..."}.

    `model=None` uses the Claude Code subscription's default model. `effort`
    defaults to "low": scoring against a fixed rubric is a bounded task, so a
    cheap, fast pass is the right trade -- bump it to "medium" if scores look
    miscalibrated. No tools are allowed (`allowed_tools=[]`) and `max_turns=1`,
    so the judge reasons once and replies -- it can't loop or touch the disk.
    """
    prompt = build_eval_prompt(scenario, decisions)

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
                    f"evaluator run failed ({message.subtype}): "
                    f"{message.errors or message.result}")
            result_text = message.result  # final, concatenated text

    text = result_text if result_text else "".join(chunks)
    if not text.strip():
        raise RuntimeError("evaluator returned no text (is the model logged in?)")

    return validate_evaluation(parse_evaluation(text))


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
    return f"evaluator model error: {error}"
