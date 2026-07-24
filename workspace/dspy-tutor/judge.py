"""LLM-as-judge for the 8-dimension pedagogy rubric, + validation against MRBench gold.

The judge is the DSPy metric's core. Per the paper, LLM judges are only *partly*
reliable on these dimensions, so `validate_judge()` measures per-dimension agreement
with human gold labels on MRBench before we trust the judge to optimize anything.

    /opt/anaconda3/envs/tutortest/bin/python .local/dspy-tutor/judge.py          # validate vs gold
    /opt/anaconda3/envs/tutortest/bin/python .local/dspy-tutor/judge.py 40       # sample size
"""
import sys
import json
from typing import Literal

import dspy

from common import (
    LABELS, DIMENSIONS, MRBENCH_V1, get_lm, load_rubric_text, labels_to_score,
)


class PedagogyJudge(dspy.Signature):
    """You are a strict pedagogy evaluator. Given a tutor/student conversation that
    ends on a student mistake or confusion, and the tutor's next response, label the
    response on each of the 8 pedagogical dimensions defined in the rubric. Judge each
    dimension independently and only from the rubric's definitions and label options.
    Use the gold solution only to check factual correctness of the tutor's content."""

    rubric: str = dspy.InputField(desc="the 8-dimension rubric with definitions, labels, and guidance")
    conversation_history: str = dspy.InputField(desc="tutor/student dialogue ending on a student mistake")
    tutor_response: str = dspy.InputField(desc="the tutor's next response, i.e. the thing being judged")
    gold_solution: str = dspy.InputField(desc="reference solution, for correctness checking only")

    Mistake_Identification: Literal["Yes", "To some extent", "No"] = dspy.OutputField()
    Mistake_Location: Literal["Yes", "To some extent", "No"] = dspy.OutputField()
    Revealing_of_the_Answer: Literal["Yes (correct)", "Yes (incorrect)", "No"] = dspy.OutputField()
    Providing_Guidance: Literal["Yes", "To some extent", "No"] = dspy.OutputField()
    Coherence: Literal["Yes", "To some extent", "No"] = dspy.OutputField()
    Actionability: Literal["Yes", "To some extent", "No"] = dspy.OutputField()
    Tutor_Tone: Literal["Encouraging", "Neutral", "Offensive"] = dspy.OutputField()
    Humanlikeness: Literal["Yes", "To some extent", "No"] = dspy.OutputField()


class Judge(dspy.Module):
    def __init__(self):
        super().__init__()
        self.judge = dspy.ChainOfThought(PedagogyJudge)
        self.rubric = load_rubric_text()

    def labels(self, conversation_history, tutor_response, gold_solution=""):
        out = self.judge(
            rubric=self.rubric,
            conversation_history=conversation_history,
            tutor_response=tutor_response,
            gold_solution=gold_solution or "Not Available",
        )
        return {dim: getattr(out, dim) for dim in DIMENSIONS}

    def score(self, conversation_history, tutor_response, gold_solution=""):
        return labels_to_score(self.labels(conversation_history, tutor_response, gold_solution))


# --- gold-label normalization (MRBench annotations vary in casing/spacing) -----
def _norm(dim, val):
    if val is None:
        return None
    v = str(val).strip()
    for canon in LABELS[dim]:
        if v.lower() == canon.lower():
            return canon
    # loose contains match, e.g. "Yes (Correct)" vs "Yes (correct)"
    for canon in LABELS[dim]:
        if v.lower().split("(")[0].strip() == canon.lower().split("(")[0].strip() and "(" in canon:
            if ("incorrect" in v.lower()) == ("incorrect" in canon.lower()):
                return canon
    return v  # leave as-is; counts as disagreement if not in space


def validate_judge(sample=30):
    """Measure per-dimension exact-match agreement between the judge and MRBench gold."""
    dspy.configure(lm=get_lm(model_env="JUDGE_MODEL", default_model="openrouter/anthropic/claude-sonnet-4.6",
                             temperature=0.0, max_tokens=1500))
    judge = Judge()
    data = json.loads(MRBENCH_V1.read_text())
    # flatten (conversation, response, gold-annotation) triples
    triples = []
    for item in data:
        conv = item.get("conversation_history", "")
        gsol = item.get("Ground_Truth_Solution", "") or ""
        for model, payload in (item.get("anno_llm_responses", {}) or {}).items():
            ann = payload.get("annotation", {}) or {}
            triples.append((conv, payload.get("response", ""), gsol, ann))
    triples = triples[:sample]
    print(f"validating judge on {len(triples)} (conversation, response) pairs from MRBench_V1")

    agree = {dim: 0 for dim in DIMENSIONS}
    seen = {dim: 0 for dim in DIMENSIONS}
    for i, (conv, resp, gsol, gold) in enumerate(triples):
        try:
            pred = judge.labels(conv, resp, gsol)
        except Exception as e:  # noqa
            print(f"  [{i}] judge error: {e}")
            continue
        for dim in DIMENSIONS:
            g = _norm(dim, gold.get(dim))
            if g is None:
                continue
            seen[dim] += 1
            if pred.get(dim) == g:
                agree[dim] += 1
        print(f"  [{i+1}/{len(triples)}] done")

    print("\n=== per-dimension agreement with human gold (exact match) ===")
    accs = []
    for dim in DIMENSIONS:
        if seen[dim]:
            acc = agree[dim] / seen[dim]
            accs.append(acc)
            print(f"  {dim:26s} {acc:5.1%}  ({agree[dim]}/{seen[dim]})")
    if accs:
        print(f"\n  MACRO-AVG agreement: {sum(accs)/len(accs):.1%}")
    print("\nInterpretation: the paper found LLM judges are only partly reliable here.")
    print("Dimensions with low agreement should be weighted down or judged more carefully.")


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    validate_judge(sample=n)
