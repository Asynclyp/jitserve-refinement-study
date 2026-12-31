"""Summarize one or more run directories as a Markdown table.

    python tools/summarize.py results/raw/<run> [results/raw/<run> ...]

Goodput comes from JITServe's own figure/utils.py. It is a weighted score: a request's
prompt tokens plus 8 times its output tokens, counting only what was on time. "Kept up"
is the output speed divided by the speed needed to serve every request as it arrives.
Later calls of a multi-call task don't count as arrivals, because a slow server delays them.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "JITServe"), str(ROOT / "tools")]
from check_run import request_rows  # noqa: E402
from figure.utils import parse_goodput  # noqa: E402

NAMES = {"jitserve": "JITServe", "vllm": "vLLM"}


def attained(normal: str, deep: str) -> dict:
    """Requests that met their target, and the total, by request type."""
    out = {}
    for name in ("Latency", "Throughput", "Collective"):
        # Type, Total, Completed, SLO Met, SLO Attain, Throughput, Goodput
        row = re.search(rf"^{name}\s+(\d+)\s+\d+\s+(\d+)\s+[\d.]+\s+[\d.]+\s+[\d.]+\s*$",
                        normal, re.MULTILINE)
        out[name] = (int(row[2]), int(row[1])) if row else (0, 0)
    met, total = (re.search(rf"^{label}\s+(\d+)", deep, re.MULTILINE) for label in
                  ("Collections Meeting SLO", "Total Collections"))
    out["Deep research"] = (int(met[1]), int(total[1])) if met and total else (0, 0)
    return out


def speed(log: Path) -> tuple:
    """Output tokens per second produced and needed, for the main client's requests."""
    tokens = sum(row[2] for row in request_rows(log.read_text(errors="replace")))
    records = [json.loads(line) for line in log.with_suffix(".jsonl").read_text().splitlines()]
    sent = [r["submit_time"] for r in records
            if r.get("submit_time") and r["type"] in ("latency", "throughput")]
    done = [r["finish_time"] for r in records if r.get("finish_time")]
    return tokens / (max(done) - min(sent)), tokens / (max(sent) - min(sent))


def main(directories: list) -> None:
    rows = []
    for directory in directories:
        for log in sorted(directory.glob("scheduler_*.log")):
            _, policy, rate, *_ = log.stem.split("_")
            deep = log.with_name(log.name.replace("scheduler_", "deepresearch_", 1))
            made, needed = speed(log)
            rows.append((float(rate), directory.name, policy,
                         parse_goodput(log, deep, "token_goodput"),
                         parse_goodput(log, deep, "request_goodput"), made, made / needed,
                         attained(log.read_text(errors="replace"),
                                  deep.read_text(errors="replace"))))
    if not rows:
        sys.exit("No scheduler_*.log files found")
    vllm = {(rate, run): goodput for rate, run, policy, goodput, *_ in rows if policy == "vllm"}
    types = list(rows[0][-1])
    print("| Requests/s | Run | System | Token goodput/s | vs vLLM | Requests on time/s | "
          "Output tokens/s | Kept up | " + " | ".join(f"{t} on time" for t in types) + " |")
    print("|" + "---|" * (8 + len(types)))
    for rate, run, policy, tokens, requests, made, share, met in sorted(rows):
        lead = f"{tokens / vllm[rate, run]:.2f}x" if vllm.get((rate, run)) else "n/a"
        print(f"| {rate:g} | {run} | {NAMES.get(policy, policy)} | {tokens:,.0f} | {lead} | "
              f"{requests:.2f} | {made:,.0f} | {share:.0%} | "
              + " | ".join(f"{a}/{b}" for a, b in met.values()) + " |")


if __name__ == "__main__":
    main([Path(d) for d in sys.argv[1:]])
