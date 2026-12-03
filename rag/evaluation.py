"""Accuracy check against known questions (user story #9).

Each case in eval_questions.json is either answerable, with the source pages that hold the answer and
keywords the answer must contain ("a|b" accepts either), or {"refuse": true} for off-topic questions.
A case can fail in retrieval (the right page never reached the model) or in the answer (wrong
source cited, keywords missing, or an unexpected refusal), and the failure says which.
"""
import json
from pathlib import Path

from .service import UNAVAILABLE

QUESTIONS_FILE = Path(__file__).with_name("eval_questions.json")


def load_cases(path=QUESTIONS_FILE) -> list[dict]:
    return json.loads(Path(path).read_text())


def has_keyword(text: str, keyword: str) -> bool:
    text = text.lower().replace("’", "'")  # the model often writes don’t with a curly apostrophe
    return any(alt.strip().lower() in text for alt in keyword.split("|"))


def check(case: dict, hits: list, result: dict | None = None) -> list[str]:
    """Failure reasons for one case ([] means pass).

    hits: the (chunk, score) pairs that cleared the refusal threshold, i.e. what the model would see.
    result: the answer() output, or None to check retrieval only.
    """
    retrieved = {c.document.url for c, _ in hits}
    if case.get("refuse"):
        if result is None:
            return [f"should refuse, but retrieved {sorted(retrieved)}"] if hits else []
        return [] if result["refused"] and result["answer"] != UNAVAILABLE else ["answered instead of refusing"]

    expected = set(case["sources"])
    failures = []
    if not retrieved & expected:
        failures.append(f"retrieval missed {sorted(expected)}; got {sorted(retrieved) or 'nothing above threshold'}")
    if result is None:
        return failures
    if result["answer"] == UNAVAILABLE:
        return failures + ["LLM unavailable"]
    if result["refused"]:
        return failures + ["refused"]
    if not {s["url"] for s in result["sources"]} & expected:
        failures.append("did not cite an expected source")
    missing = [k for k in case["keywords"] if not has_keyword(result["answer"], k)]
    if missing:
        failures.append(f"answer missing {missing}")
    return failures
