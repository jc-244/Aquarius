"""Baseline -> MIPROv2 -> compare. The main event.

1. Score the current Socratic tutor prompt on the DSP dev set (baseline).
2. Run MIPROv2 to rewrite the instruction / pick few-shot demos, maximizing the
   rubric metric (judged by the validated LLM judge).
3. Print baseline vs optimized, and dump the optimized instruction + demos so it can
   be pasted back into ws-bridge.js:2396.

    /opt/anaconda3/envs/tutortest/bin/python .local/dspy-tutor/run_optimize.py
    JUDGE_MODEL=openrouter/anthropic/claude-sonnet-4.6 TUTOR_MODEL=openrouter/anthropic/claude-haiku-4.5 \
        /opt/anaconda3/envs/tutortest/bin/python .local/dspy-tutor/run_optimize.py
"""
import json
import pathlib

import dspy
from dspy.teleprompt import MIPROv2

from common import get_lm, load_devset, labels_to_score
from judge import Judge
from tutor import Tutor

HERE = pathlib.Path(__file__).resolve().parent

# One judge instance reused across the run (its own LM configured below).
_judge = None
_judge_lm = None


def rubric_metric(example, pred, trace=None):
    """DSPy metric: judge the tutor's response, return scalar tutor quality in [0,1]."""
    global _judge
    resp = getattr(pred, "tutor_response", "") or ""
    if not resp.strip():
        return 0.0
    # judge runs under its own (stronger, deterministic) LM
    with dspy.context(lm=_judge_lm):
        labels = _judge.labels(example.conversation_history, resp, getattr(example, "ground_truth_solution", ""))
    return labels_to_score(labels)


def evaluate(program, devset, tutor_lm):
    scores = []
    with dspy.context(lm=tutor_lm):
        for ex in devset:
            try:
                pred = program(conversation_history=ex.conversation_history)
            except Exception as e:  # noqa
                print(f"  tutor error on {ex.topic}: {e}")
                scores.append(0.0)
                continue
            s = rubric_metric(ex, pred)
            scores.append(s)
            print(f"  [{s:.2f}] {ex.topic}")
    return sum(scores) / len(scores) if scores else 0.0


def main():
    global _judge, _judge_lm
    tutor_lm = get_lm(model_env="TUTOR_MODEL", default_model="openrouter/anthropic/claude-haiku-4.5",
                      temperature=0.35, max_tokens=1200)
    _judge_lm = get_lm(model_env="JUDGE_MODEL", default_model="openrouter/anthropic/claude-sonnet-4.6",
                       temperature=0.0, max_tokens=1500)
    dspy.configure(lm=tutor_lm)
    _judge = Judge()

    devset = load_devset()
    # simple split
    n = len(devset)
    split = max(1, int(n * 0.5))
    trainset, valset = devset[:split], devset[split:] or devset[:split]
    print(f"dev set: {n} scenarios  (train {len(trainset)} / val {len(valset)})\n")

    print("=== BASELINE (current Socratic prompt) ===")
    baseline = Tutor()
    base_score = evaluate(baseline, valset, tutor_lm)
    print(f"\nBASELINE macro rubric score: {base_score:.3f}\n")

    print("=== OPTIMIZING with MIPROv2 ===")
    opt = MIPROv2(
        metric=rubric_metric,
        prompt_model=_judge_lm,   # strong model proposes instructions
        task_model=tutor_lm,      # the tutor model actually runs the task
        auto="light",
        num_threads=4,
        verbose=True,
    )
    optimized = opt.compile(
        Tutor(),
        trainset=trainset,
        valset=valset,
        max_bootstrapped_demos=2,
        max_labeled_demos=2,
        requires_permission_to_run=False,
    )

    print("\n=== OPTIMIZED ===")
    opt_score = evaluate(optimized, valset, tutor_lm)
    print(f"\nOPTIMIZED macro rubric score: {opt_score:.3f}")
    print(f"BASELINE  macro rubric score: {base_score:.3f}")
    print(f"DELTA: {opt_score - base_score:+.3f}")

    # dump the winning program so we can read the new instruction + demos
    out = HERE / "optimized_program.json"
    try:
        optimized.save(str(out))
        print(f"\nsaved optimized program -> {out}")
    except Exception as e:  # noqa
        print(f"(could not save program: {e})")
    # also dump a human-readable instruction
    try:
        instr = optimized.respond.signature.instructions
        (HERE / "optimized_instruction.txt").write_text(instr)
        print("saved optimized instruction -> optimized_instruction.txt")
        print("\n--- OPTIMIZED INSTRUCTION (paste candidate for ws-bridge.js:2396) ---")
        print(instr)
    except Exception as e:  # noqa
        print(f"(could not extract instruction: {e})")


if __name__ == "__main__":
    main()
