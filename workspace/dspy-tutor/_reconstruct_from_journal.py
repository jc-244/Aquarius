"""Rebuild devset.json + rubric.json from the ingredients-workflow journal.

ONE-TIME / NON-PORTABLE — kept only for provenance. The JOURNAL path below points at
a machine-specific agent-run journal that does not exist on other machines, so this
script will NOT run for anyone else. devset.json and rubric.json (already generated,
committed alongside) are the real, self-contained artifacts; this file just records
HOW they were produced.

The workflow returned scenarios + rubric + adversarial verdicts as DATA (it never
wrote files). Scenario ids ('2-1') and verdict ids (slugs) don't join, but all 32
returned verdicts are keep=true and only 2 carry corrections, which we map back to
their scenarios by topic and apply (one of them fixed a real math error in the
original ground truth).
"""
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
JOURNAL = pathlib.Path(
    "/Users/chichuman/.claude/projects/-Users-chichuman-Documents-GitHub-Aquarius/"
    "eda7913e-1b6e-4a5c-910f-f8c56c8e8642/subagents/workflows/wf_89276838-0f7/journal.jsonl"
)

results = []
for line in JOURNAL.read_text().splitlines():
    try:
        j = json.loads(line)
    except Exception:
        continue
    if j.get("type") == "result":
        results.append(j.get("result"))

scenarios, verdicts, rubric = [], [], None
for r in results:
    if isinstance(r, dict) and "scenarios" in r:
        scenarios += r["scenarios"]
    if isinstance(r, dict) and "keep" in r:
        verdicts.append(r)
    if isinstance(r, dict) and "dimensions" in r:
        rubric = r

# --- map the corrected verdicts to scenarios by topic keyword -----------------
corrections = [v for v in verdicts if v.get("corrected")]
CORR_MATCH = {
    "linearity vs. affine": None,   # -> system-classification-linearity-affine
    "combination of discrete-time": None,  # -> zir-dt-modes-gamma-n
}
def match_topic(topic):
    t = topic.lower()
    for key in CORR_MATCH:
        if key in t:
            return key
    return None

corr_by_key = {}
for v in corrections:
    cid = v.get("id", "")
    if "affine" in cid:
        corr_by_key["linearity vs. affine"] = v["corrected"]
    elif "gamma" in cid or "zir-dt" in cid:
        corr_by_key["combination of discrete-time"] = v["corrected"]

# --- build devset -------------------------------------------------------------
devset, applied = [], []
for s in scenarios:
    row = {
        "id": s["id"],
        "topic": s["topic"],
        "source_pages": s.get("source_pages", []),
        "conversation_history": s["conversation_history"],
        "ground_truth_solution": s.get("ground_truth_solution", ""),
        "student_mistake": s.get("student_mistake", ""),
    }
    key = match_topic(s["topic"])
    if key and corr_by_key.get(key):
        c = corr_by_key[key]
        if c.get("conversation_history"):
            row["conversation_history"] = c["conversation_history"]
        if c.get("ground_truth_solution"):
            row["ground_truth_solution"] = c["ground_truth_solution"]
        row["_corrected"] = True
        applied.append(s["id"])
    devset.append(row)

(HERE / "devset.json").write_text(json.dumps(devset, ensure_ascii=False, indent=2))

# --- write rubric -------------------------------------------------------------
if rubric:
    (HERE / "rubric.json").write_text(json.dumps(rubric, ensure_ascii=False, indent=2))

# --- report -------------------------------------------------------------------
import collections
clusters = collections.Counter(r["id"].split("-")[0] for r in devset)
print(f"scenarios: {len(scenarios)}  verdicts: {len(verdicts)} (all keep=true)")
print(f"devset.json written: {len(devset)} examples across {len(clusters)} topic clusters")
print(f"corrections applied to scenarios: {applied}")
print(f"rubric.json written: {len(rubric['dimensions']) if rubric else 0} dimensions")
missing = [r['id'] for r in devset if not r['ground_truth_solution'] or not r['conversation_history']]
print(f"rows missing conv/solution (should be 0): {missing}")
