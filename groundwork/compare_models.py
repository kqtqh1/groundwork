"""Compare embedding models on the retrieval benchmark and store each run in benchmark history.

Each model runs in a fresh Python process, so load time and peak memory are measured cleanly.
Processes run with HF_HUB_OFFLINE=1 unless --allow-download is given: a model that is not already
in the local Hugging Face cache is reported as unavailable, never downloaded.

    uv run python -m groundwork.compare_models                      # every known model that is cached
    uv run python -m groundwork.compare_models BAAI/bge-small-en-v1.5
    uv run python -m groundwork.compare_models --allow-download BAAI/bge-m3

Choose models on the dev split; the test split is for final reporting only.
"""
import argparse
import json
import os
import resource
import subprocess
import sys
from uuid import uuid4


def child(name, split, rerank=False):
    from groundwork import evaluation
    from groundwork import research

    report = evaluation.benchmark(split=split, embedding=name, rerank=rerank)
    # Linux reports ru_maxrss in kilobytes
    report["resources"]["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    report["name"] = f"{name.split('/')[-1]} · {report['config']['dataset_version']} · {report['split']}"
    run_id = uuid4().hex
    research.save_run(run_id, report)
    print(json.dumps(dict(run=run_id, resources=report["resources"], by_split=report["by_split"]["hybrid"],
                          dense=report["by_split"]["dense"], rerank=report["by_split"].get("rerank"),
                          by_language=report["by_language"]["hybrid"],
                          rerank_language=report["by_language"].get("rerank"))))


def fmt(v):
    return "n/a" if v is None else f"{v:.3f}"


def main():
    from groundwork import evaluation

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="*", help="model names (default: all known models)")
    parser.add_argument("--split", choices=("all", "dev", "test"), default="all")
    parser.add_argument("--allow-download", action="store_true", help="let Hugging Face download missing models")
    parser.add_argument("--rerank", action="store_true", help="also score the cross-encoder reranker")
    parser.add_argument("--child", help=argparse.SUPPRESS)
    args = parser.parse_args()
    split = None if args.split == "all" else args.split
    if args.child:
        return child(args.child, split, args.rerank)

    env = dict(os.environ) | ({} if args.allow_download else {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"})
    for name in args.models or evaluation.EMBEDDING_MODELS:
        print(f"\n{name}", flush=True)
        proc = subprocess.run([sys.executable, "-m", "groundwork.compare_models", "--child", name, "--split", args.split, *(["--rerank"] if args.rerank else [])],
                              env=env, capture_output=True, text=True)
        lines = proc.stdout.strip().splitlines()
        if proc.returncode or not lines:
            error = (proc.stderr.strip().splitlines() or ["no output"])[-1]
            print(f"  unavailable: {error[:300]}")
            continue
        out = json.loads(lines[-1])
        r = out["resources"]
        print(f"  run {out['run']}  load {r['load_s']} s  index {r['index_s']} s ({r['passages']} passages)  "
              f"peak memory {r['peak_rss_mb']} MB")
        for part, scores in out["by_split"].items():
            dense = out["dense"][part]
            print(f"  {part:5} hybrid recall {fmt(scores['recall'])} mrr {fmt(scores['rr'])} ndcg {fmt(scores['ndcg'])} "
                  f"median {scores['latency_ms']['median']} ms | dense recall {fmt(dense['recall'])} mrr {fmt(dense['rr'])}")
            if out["rerank"]:
                ce = out["rerank"][part]
                print(f"        cross-encoder recall {fmt(ce['recall'])} mrr {fmt(ce['rr'])} ndcg {fmt(ce['ndcg'])} "
                      f"median {ce['latency_ms']['median']} ms")
        for lang, scores in out["by_language"].items():
            ce = (out["rerank_language"] or {}).get(lang)
            print(f"  {lang:5} hybrid recall {fmt(scores['recall'])} mrr {fmt(scores['rr'])}"
                  + (f" | cross-encoder recall {fmt(ce['recall'])} mrr {fmt(ce['rr'])}" if ce else ""))


if __name__ == "__main__":
    main()
