# DSPy tutor-prompt optimization — offline research experiment

Use [DSPy](https://dspy.ai) to **automatically optimize** the Fourier tutor's `/api/ask`
Socratic renderer prompt (the system prompt at `app/ws-bridge.js:2396`), scored against
the **NAACL-2025 8-dimension pedagogy rubric** ("Unifying AI Tutor Evaluation", Maurya et
al. — the basis of the BEA-2025 shared task, the de-facto standard for AI-tutor pedagogy
evaluation).

**Offline only.** The app keeps its Node LLM calls exactly as they are. DSPy runs here,
in Python, produces a candidate prompt, and *the human pastes the winner back into
`ws-bridge.js` by hand*. The app never imports DSPy and gains no Python dependency.

---

## Status (2026-07)

| check | result |
|-------|--------|
| Whole pipeline runs end-to-end, **no key** (DSPy `DummyLM`) | ✅ passes (also caught+fixed a missing `optuna` dep) |
| Real-model smoke, 3 examples (Anthropic direct) | ✅ 8 typed judge fields parse; key/slug OK |
| Judge vs MRBench human gold (3-example smoke) | ✅ macro **95.2%** (7 dims perfect, Tutor_Tone 2/3) — *smoke only, not the real 30+ calibration* |
| Tutor (haiku-4.5) baseline output | ✅ genuinely Socratic (counter-example, no answer reveal) |
| **Full calibration (`judge.py 30`)** | ⬜ not run |
| **Optimization run (`run_optimize.py`) → delta** | ⬜ **not run** — there is no optimized prompt yet |

So: **the harness is built and verified to run; no optimization result exists yet.**

---

## Three buckets (this is important)

This folder is **research material**, not a product feature. Keep the lines clear:

1. **① One-time experiment** — `run_optimize.py`, `devset.json`, `smoke_mock.py`,
   `_reconstruct_from_journal.py`. Run once, produces a number (baseline→optimized delta)
   and a candidate prompt, then archive. Does not ship.
2. **② Reusable capability** — `judge.py` + `rubric.json` + the scoring half of
   `common.py`. An automated "tutor pedagogy evaluator": score/regression-test *any*
   tutor prompt against the 8 dimensions. Has ongoing value beyond this one experiment.
3. **③ The only real feature** — the *optimized instruction*, once it exists and is
   trusted, pasted into `app/ws-bridge.js:2396`. That is the sole thing that touches the
   shipped product. **It does not exist yet** and, when it does, ships via a **separate,
   focused app PR** (change only that prompt), not bundled with this research code.

`tutor.py` is the seam: it holds a **copy** of the current live Socratic prompt as the
optimization baseline. The optimized version of it is the future ③.

---

## Layout

| file | bucket | what |
|------|--------|------|
| `common.py` | ①②③ shared | LM config (auto-detects Anthropic **or** OpenRouter key), 8-dim label spaces, `labels_to_score`, rubric/devset loaders |
| `judge.py` | ② | LLM-as-judge (8-dim) **+ `validate_judge()`** — agreement vs MRBench human gold |
| `rubric.json` | ② | full rubric (definitions + per-dim judge guidance + examples) — the judge-prompt source |
| `tutor.py` | ③ seam | the tutor being optimized; instruction = verbatim copy of the live Socratic prompt |
| `run_optimize.py` | ① | baseline → MIPROv2 → compare; dumps the optimized instruction |
| `devset.json` | ① | 36 DSP mistake-remediation scenarios, 9 topic clusters (see provenance) |
| `smoke_mock.py` | ① | proves the pipeline runs with **zero key** via DSPy `DummyLM` |
| `_reconstruct_from_journal.py` | provenance | ONE-TIME / non-portable; records how `devset.json`+`rubric.json` were built |
| `requirements.txt` | — | `dspy==3.2.1`, `optuna==4.9.0`, `pypdf==6.14.2` |

---

## How to run

```bash
# 1. deps — into a DEDICATED env, never a base/system python
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. clone the MRBench/rubric repo (gold labels for judge calibration) and point at it
git clone https://github.com/kaushal0494/UnifyingAITutorEvaluation.git
export MRBENCH_REPO=/abs/path/to/UnifyingAITutorEvaluation   # default: ~/Documents/GitHub/UnifyingAITutorEvaluation

# 3. give ONE key (this folder's .env is git-ignored; the key never enters the repo)
echo 'ANTHROPIC_API_KEY=sk-ant-...'   > workspace/dspy-tutor/.env   # Anthropic direct, OR
echo 'OPENROUTER_API_KEY=sk-or-...'   > workspace/dspy-tutor/.env   # OpenRouter

# 4. run
python workspace/dspy-tutor/judge.py 3      # cheap real-model smoke (slug + parsing)
python workspace/dspy-tutor/judge.py 30     # real judge-vs-gold calibration
python workspace/dspy-tutor/run_optimize.py # baseline -> optimize -> delta
python workspace/dspy-tutor/smoke_mock.py   # no key needed; proves plumbing only
```

**Key handling.** An **Anthropic** key (`sk-ant-…`) or an **OpenRouter** key (`sk-or-…`)
both work — `common.get_lm()` auto-detects which is present and picks the right models
(tutor = Claude Haiku 4.5 to mirror production; judge = a stronger Claude). An **OpenAI**
key only reaches GPT models, so the tutor would not be the production model — fine for a
plumbing check, not for a transferable result. If running against Anthropic through a
proxy environment, unset `ANTHROPIC_BASE_URL` so the key hits `api.anthropic.com`.

---

## Metric

Each dimension's label maps to a sub-score encoding its desired label ("desiderata" from
the paper): `Yes`=1 / `To some extent`=0.5 / `No`=0 for guidance, identification, etc.;
**`Revealing of the Answer`: `No`=1** (a good tutor does *not* hand over the answer);
`Tutor_Tone`: `Encouraging`=1 / `Neutral`=0.5 / `Offensive`=0. The tutor's score is the
mean of the 8 sub-scores. See `common.SCORE`.

## Provenance

- **Rubric** (`rubric.json`) — transcribed from the paper's human-annotation guideline
  (definitions, label spaces, and per-dimension judging guidance). Source of truth:
  `github.com/kaushal0494/UnifyingAITutorEvaluation`.
- **Dev set** (`devset.json`) — 36 DSP mistake-remediation scenarios (student turn ends
  on a genuine misconception), 9 topic clusters spanning the syllabus (background math,
  energy/power, signal operations, elementary signals, system classification, CT
  zero-input/stability, convolution, DT difference equations, DT stability/convolution).
  Generated from the project's textbook OCR and then **adversarially verified** (each
  checked for `dsp_correct` / `genuine_mistake` / `remediation_appropriate`); 2 were
  auto-corrected, one of which fixed a real numerical error in a draft solution.

## Honest limits

- **No result yet.** Everything is verified to *run*; the optimization delta is unknown
  until `run_optimize.py` is actually run with a key.
- **Judge reliability is imperfect** (the paper's own finding). Always read
  `validate_judge()` output before trusting any delta; down-weight low-agreement
  dimensions. The 95.2% above is a 3-example *smoke*, not the real calibration.
- **The judge is stochastic on newer models** — `claude-sonnet-5` only accepts
  `temperature=1`, so the judge can't be made fully deterministic on it. Expect run-to-run
  jitter; average over runs or pick a temperature-0-capable judge if that matters.
- **Rubric domain gap** — MRBench is *math* and only the mistake-remediation turn. The
  rubric is domain-general and transfers; the DSP dev set is ours.
- **Baseline is already strong** — the hand-written Socratic prompt scores well by eye, so
  MIPRO's headroom may be small. A small/zero delta is a legitimate finding ("current
  prompt is near-optimal"), not a failure.
- `auto="light"` MIPRO is a first pass; scale up only once the judge is trusted and the
  dev set is larger.
