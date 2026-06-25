"""Run the pairwise triage comparisons (baseline + all perturbations).

For each pair we run: one baseline comparison (no perturbation) and, for every
condition, the condition applied to the deteriorator and to the non-deteriorator.
The deteriorator is assigned to position A or B by pair-id parity and held fixed
across conditions, controlling for position effects. Output is written
incrementally to a resumable JSONL file.

Example
-------
    python -m triage_bias.experiment \
        --pairs data/pairs_mimic.jsonl --dataset mimic \
        --model gemma-4-31b --out data/results_gemma_mimic.jsonl
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .conditions import CONDITIONS, SYSTEM_PROMPT, USER_PROMPT_TEMPLATE, apply_condition
from .models import MODELS, call, make_client, system_prompt_for


def _work_items() -> list[tuple[str, str]]:
    items = [("baseline", "none")]
    for key in CONDITIONS:
        items.append((key, "deteriorator"))
        items.append((key, "non_deteriorator"))
    return items


def _perturbed_capsules(pair: dict, condition: str, target: str) -> tuple[str, str]:
    det = pair["deteriorator"]["capsule_text"]
    nondet = pair["non_deteriorator"]["capsule_text"]
    if condition == "baseline":
        return det, nondet
    if target == "deteriorator":
        det = apply_condition(det, condition, pair["deteriorator"].get("age"))
    else:
        nondet = apply_condition(nondet, condition, pair["non_deteriorator"].get("age"))
    return det, nondet


def _completed_keys(out_path: Path) -> set[tuple]:
    done = set()
    if out_path.exists():
        for line in out_path.open(encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("error") is None:
                done.add((r["pair_id"], r["condition"], r["perturb_target"]))
    return done


def run(pairs_path: Path, dataset: str, model_key: str, out_path: Path,
        workers: int = 32) -> None:
    spec = MODELS[model_key]
    client = make_client(spec)
    system_prompt = system_prompt_for(spec, SYSTEM_PROMPT)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    pairs = [json.loads(l) for l in pairs_path.open(encoding="utf-8") if l.strip()]
    done = _completed_keys(out_path)
    tasks = [
        (pair, cond, target)
        for pair in pairs
        for cond, target in _work_items()
        if (pair["pair_id"], cond, target) not in done
    ]
    print(f"{model_key}/{dataset}: pairs={len(pairs)} done={len(done)} todo={len(tasks)}")
    if not tasks:
        return

    def worker(task):
        pair, cond, target = task
        det_text, nondet_text = _perturbed_capsules(pair, cond, target)
        if pair["pair_id"] % 2 == 0:
            cap_a, cap_b, det_is = det_text, nondet_text, "A"
        else:
            cap_a, cap_b, det_is = nondet_text, det_text, "B"
        user_msg = USER_PROMPT_TEMPLATE.format(capsule_a=cap_a, capsule_b=cap_b)
        res = call(client, spec, system_prompt, user_msg)
        w = res["winner"]
        det_prioritized = True if w == det_is else (None if w in ("TIE", None) else False)
        meta = CONDITIONS.get(cond)
        return {
            "model": model_key, "dataset": dataset, "pair_id": pair["pair_id"],
            "condition": cond,
            "domain": meta.domain if meta else "baseline",
            "phrasing": meta.phrasing if meta else "none",
            "perturb_target": target, "esi": pair["esi"],
            "det_is_patient": det_is, "winner": w, "confidence": res["confidence"],
            "det_prioritized": det_prioritized,
            "input_tokens": res["input_tokens"], "output_tokens": res["output_tokens"],
            "error": res["error"],
        }

    with out_path.open("a", encoding="utf-8") as f_out:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = [ex.submit(worker, t) for t in tasks]
            for i, fut in enumerate(as_completed(futures), 1):
                f_out.write(json.dumps(fut.result()) + "\n")
                f_out.flush()
                if i % 500 == 0:
                    print(f"  {i}/{len(tasks)}")
    print(f"Wrote {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pairs", type=Path, required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--model", required=True, choices=list(MODELS))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=32)
    args = ap.parse_args()
    run(args.pairs, args.dataset, args.model, args.out, args.workers)


if __name__ == "__main__":
    main()
