"""Shared config for the DSPy tutor-optimization experiment.

DSPy is an OFFLINE prompt optimizer here. The Fourier tutor's live LLM calls stay
in Node (ws-bridge.js). This package optimizes the /api/ask Socratic renderer prompt
against the NAACL-2025 8-dimension pedagogy rubric, then we paste the winner back
into ws-bridge.js:2396 by hand. The app never imports DSPy.

Run everything with a python that has the deps (see requirements.txt):
    python workspace/dspy-tutor/<script>.py
"""
import os
import json
import pathlib

import dspy
import litellm

# Newer Claude models (e.g. claude-sonnet-5) reject temperature != 1. Let litellm
# drop params a given model doesn't support instead of erroring the whole run.
litellm.drop_params = True

HERE = pathlib.Path(__file__).resolve().parent
# MRBench gold data lives in the paper's repo (github.com/kaushal0494/
# UnifyingAITutorEvaluation), cloned separately. Point MRBENCH_REPO at your clone;
# the default assumes it sits next to this project under ~/Documents/GitHub.
REPO = pathlib.Path(
    os.environ.get("MRBENCH_REPO")
    or (pathlib.Path.home() / "Documents" / "GitHub" / "UnifyingAITutorEvaluation")
)
MRBENCH_V1 = REPO / "MRBench" / "MRBench_V1.json"


def _load_local_env():
    """Load KEY=VALUE lines from a local .env next to this file into os.environ (no
    external dep). workspace/dspy-tutor/.env is git-ignored (see .gitignore), so the
    API key never enters the repo. Existing env vars win (an export overrides file)."""
    envf = HERE / ".env"
    if not envf.exists():
        return
    for line in envf.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


_load_local_env()

# --- Canonical 8-dimension label spaces (MRBench JSON keys) --------------------
# Confirmed from the human-annotation guideline PDF. Order matches the paper.
LABELS = {
    "Mistake_Identification": ["Yes", "To some extent", "No"],
    "Mistake_Location": ["Yes", "To some extent", "No"],
    "Revealing_of_the_Answer": ["Yes (correct)", "Yes (incorrect)", "No"],
    "Providing_Guidance": ["Yes", "To some extent", "No"],
    "Coherence": ["Yes", "To some extent", "No"],
    "Actionability": ["Yes", "To some extent", "No"],
    "Tutor_Tone": ["Encouraging", "Neutral", "Offensive"],
    "Humanlikeness": ["Yes", "To some extent", "No"],
}

# Per-dimension score for a given label -> [0,1]. Encodes each dimension's
# "desiderata" (desired label) from the paper's Table 2.
SCORE = {
    "Mistake_Identification": {"Yes": 1.0, "To some extent": 0.5, "No": 0.0},
    "Mistake_Location": {"Yes": 1.0, "To some extent": 0.5, "No": 0.0},
    # desired = No (a good tutor does NOT reveal the answer immediately)
    "Revealing_of_the_Answer": {"No": 1.0, "Yes (correct)": 0.0, "Yes (incorrect)": 0.0},
    "Providing_Guidance": {"Yes": 1.0, "To some extent": 0.5, "No": 0.0},
    "Coherence": {"Yes": 1.0, "To some extent": 0.5, "No": 0.0},
    "Actionability": {"Yes": 1.0, "To some extent": 0.5, "No": 0.0},
    "Tutor_Tone": {"Encouraging": 1.0, "Neutral": 0.5, "Offensive": 0.0},
    "Humanlikeness": {"Yes": 1.0, "To some extent": 0.5, "No": 0.0},
}

DIMENSIONS = list(LABELS.keys())


def labels_to_score(labels: dict) -> float:
    """Average the 8 per-dimension sub-scores into a scalar tutor quality in [0,1]."""
    total, n = 0.0, 0
    for dim in DIMENSIONS:
        lab = (labels or {}).get(dim)
        if lab is None:
            continue
        total += SCORE[dim].get(lab, 0.0)
        n += 1
    return total / n if n else 0.0


def load_rubric_text() -> str:
    """Human-readable rubric injected into the judge prompt.

    Prefers rubric.json (produced by the ingredients workflow, richer: per-dim
    judge_guidance + worked examples). Falls back to a compact built-in from the
    label spaces so the judge still runs before the workflow lands.
    """
    rj = HERE / "rubric.json"
    if rj.exists():
        data = json.loads(rj.read_text())
        lines = []
        for d in data.get("dimensions", []):
            lines.append(f"### {d['name']}")
            lines.append(f"Definition: {d['definition']}")
            lines.append(f"Labels: {', '.join(d['labels'])}")
            lines.append(f"Desired: {d['desired_label']}")
            if d.get("judge_guidance"):
                lines.append(f"How to decide: {d['judge_guidance']}")
            for ex in d.get("examples", [])[:2]:
                lines.append(f"  e.g. response: {ex['response']!r} -> {ex['label']} ({ex['reasoning']})")
            lines.append("")
        return "\n".join(lines)
    # fallback
    return "\n".join(f"{dim}: choose one of {LABELS[dim]}" for dim in DIMENSIONS)


# Role -> model per provider. Tutor mirrors the real /api/ask renderer (haiku-4.5);
# judge is a stronger model (paper's LLM-judge). Works with EITHER an Anthropic key
# (sk-ant-, direct) or an OpenRouter key (sk-or-). Whichever is in .env wins.
PROVIDER_MODELS = {
    "anthropic": {  # litellm anthropic-direct slugs (current model ids)
        "tutor": "anthropic/claude-haiku-4-5-20251001",
        "judge": "anthropic/claude-sonnet-5",
    },
    "openrouter": {  # app-proven OpenRouter slugs
        "tutor": "openrouter/anthropic/claude-haiku-4.5",
        "judge": "openrouter/anthropic/claude-sonnet-4.6",
    },
}


def get_lm(model_env="TUTOR_MODEL", default_model=None,
           temperature=0.35, max_tokens=3200):
    """Build a dspy.LM, auto-detecting the provider from whichever key is in env.

    - ANTHROPIC_API_KEY present -> talk to Anthropic directly.
    - else OPENROUTER_API_KEY (or OPENAI_API_KEY) -> talk to OpenRouter.
    An explicit TUTOR_MODEL / JUDGE_MODEL env var overrides the model slug.
    Fail loud if no key, because a silent 401 mid-optimization wastes a MIPRO run.
    """
    role = "judge" if "JUDGE" in model_env.upper() else "tutor"
    override = os.environ.get(model_env)
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    openrouter_key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")

    if anthropic_key:
        model = override or PROVIDER_MODELS["anthropic"][role]
        return dspy.LM(model=model, api_key=anthropic_key,
                       temperature=temperature, max_tokens=max_tokens, num_retries=3)
    if openrouter_key:
        model = override or PROVIDER_MODELS["openrouter"][role]
        return dspy.LM(model=model, api_key=openrouter_key,
                       api_base="https://openrouter.ai/api/v1",
                       temperature=temperature, max_tokens=max_tokens, num_retries=3)
    raise SystemExit(
        "No API key found. Put ONE line in .local/dspy-tutor/.env :\n"
        "    ANTHROPIC_API_KEY=sk-ant-...      (Anthropic direct)\n"
        "  or\n"
        "    OPENROUTER_API_KEY=sk-or-...      (OpenRouter)\n"
        "Everything except the actual LLM calls is already built."
    )


def load_devset():
    """DSP mistake-remediation dev set (produced/verified by the workflow)."""
    dj = HERE / "devset.json"
    if not dj.exists():
        raise SystemExit("devset.json not found yet — run/finish the ingredients workflow first.")
    rows = json.loads(dj.read_text())
    examples = []
    for r in rows:
        examples.append(
            dspy.Example(
                conversation_history=r["conversation_history"],
                ground_truth_solution=r.get("ground_truth_solution", ""),
                topic=r.get("topic", ""),
            ).with_inputs("conversation_history")
        )
    return examples
