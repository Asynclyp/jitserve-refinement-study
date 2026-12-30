"""Check that a run_baseline.sh output directory is complete and usable.

    python tools/check_run.py results/raw/<run> results/raw/<run>/trace.json

Exits with status 1 if any check fails. It checks the data, not whether the
results are good.
"""
import csv
import json
import re
import sys
from collections import Counter
from statistics import median
from pathlib import Path

from arrivals import arrivals

TOT_REQUESTS = 8  # one Tree-of-Thoughts task: 2 rounds x (3 thoughts + 1 vote)


def request_rows(text: str) -> list:
    """(collection_id, input_len, output_len, ttft) from the per-request table."""
    table = text.split("Per-Request Metrics:")[-1] if "Per-Request Metrics:" in text else ""
    return [(int(m[1]), int(m[2]), int(m[3]), float(m[4])) for m in re.finditer(
        r"^(\d+) +(\d+) +(\d+) +([\d.]+) +[\d.]+ +[\d.]+ ", table, re.MULTILINE)]


def server_sections(text: str) -> dict:
    parts = re.split(r"Starting test: policy=(\w+), rate=([\d.]+)[^\n]*\n", text)
    return {(parts[i], parts[i + 1]): parts[i + 2] for i in range(1, len(parts), 3)}


def main(directory: Path, trace_path: Path) -> bool:
    ok = True

    def check(passed: bool, label: str, detail: str = "") -> None:
        nonlocal ok
        ok &= passed
        print(f"{'PASS' if passed else 'FAIL'}  {label}" + (f": {detail}" if detail else ""))

    trace = json.loads(trace_path.read_text())
    single = {i for i, r in enumerate(trace) if r["request_type"] != 2}
    tot = {i for i, r in enumerate(trace) if r["request_type"] == 2}
    server = server_sections((directory / "server.log").read_text(errors="replace"))
    inputs = {}

    for path in sorted(directory.glob("scheduler_*.log")):
        _, policy, rate, *_ = path.stem.split("_")
        run = f"{policy} at {rate} RPS"
        rows = request_rows(path.read_text(errors="replace"))
        counts = Counter(row[0] for row in rows)
        missing = [i for i in single if counts[i] != 1]
        check(not missing, f"{run}: every single request recorded once",
              f"{len(single) - len(missing)}/{len(single)}")
        broken = [i for i in tot if counts[i] != TOT_REQUESTS]
        check(not broken, f"{run}: every Tree-of-Thoughts task has {TOT_REQUESTS} requests",
              f"{len(tot) - len(broken)}/{len(tot)}")
        empty = sum(1 for row in rows if row[2] == 0 or row[3] <= 0)
        check(empty == 0, f"{run}: requests have output and a first-token time",
              f"{empty} without")
        inputs[policy, rate] = {row[0]: row[1] for row in rows if row[0] in single}

        deep_path = path.with_name(path.name.replace("scheduler_", "deepresearch_", 1))
        deep = deep_path.read_text(errors="replace") if deep_path.exists() else ""
        total, done = (re.search(rf"^{name} Requests +(\d+)", deep, re.MULTILINE)
                       for name in ("Total", "Completed"))
        check(bool(total and done) and total[1] == done[1],
              f"{run}: deep-research requests completed",
              f"{done[1]}/{total[1]}" if total and done else "no results in log")

        settings = (directory / "environment.txt").read_text()
        real = "real_prompts: 1" in settings
        mode = re.search(r"Using (\w+) trace pattern", path.read_text(errors="replace"))
        check(bool(mode) and (mode[1] == "real") == real, f"{run}: the intended prompts were sent",
              f"{mode[1] if mode else 'unknown'} pattern")

        # The recorded requests must agree with the clients' own summaries.
        records = [json.loads(line) for p in (path, deep_path)
                   if p.with_suffix(".jsonl").exists()
                   for line in p.with_suffix(".jsonl").read_text().splitlines()]
        want = {}
        for name, kind in (("Latency", "latency"), ("Throughput", "throughput"),
                           ("Collective", "tree_of_thoughts")):
            row = re.search(rf"^{name} +(\d+) +\d+ +(\d+) ", path.read_text(errors="replace"),
                            re.MULTILINE)
            want[kind] = (int(row[1]), int(row[2])) if row else None
        # Deep-research goodput counts whole tasks ("collections") that meet the SLO.
        met = re.search(r"^Collections Meeting SLO +(\d+)", deep, re.MULTILINE)
        want["deep_research"] = (int(total[1]), int(met[1])) if total and met else None
        # The client's summary leaves out Tree-of-Thoughts tasks that failed.
        got = {kind: (sum(r["type"] == kind and r["error"] != "task failed" for r in records),
                      sum(r["type"] == kind and r["slo_met"] for r in records))
               for kind in want}
        got["deep_research"] = (got["deep_research"][0], len(
            {r["collection_id"] for r in records
             if r["type"] == "deep_research" and r["slo_met"]}))
        check(got == want, f"{run}: per-request records match the summary",
              f"{len(records)} records" if got == want else f"got {got}, summary {want}")

        # Compare when each client sent its requests with the Azure trace. A client's own
        # start time isn't recorded, so take the median difference as its start.
        total_prompts = int(re.search(r"num_prompts: (\d+)", settings)[1])
        expected = arrivals(total_prompts, total_prompts - len(trace), float(rate))
        starts = []
        for client, times in zip(("main", "deep-research"), expected):
            first = {}   # a task's first request
            for r in records:
                if (r["type"] == "deep_research") == (client == "deep-research") \
                        and r.get("submit_time"):
                    i = r["collection_id"]
                    first[i] = min(first.get(i, r["submit_time"]), r["submit_time"])
            gaps = [first[i] - times[i] for i in first]
            starts += [median(gaps)] if gaps else []
            late = sorted(abs(g - starts[-1]) for g in gaps)
            check(len(late) >= 0.95 * len(times) and late[int(0.95 * (len(late) - 1))] <= 0.5,
                  f"{run}: the {client} client followed the Azure trace",
                  f"{len(late)}/{len(times)} requests, 95% within "
                  f"{late[int(0.95 * (len(late) - 1))]:.3f} s" if late else "nothing sent")
        check(len(starts) == 2 and abs(starts[0] - starts[1]) <= 15,
              f"{run}: both clients started together",
              f"{abs(starts[0] - starts[1]):.1f} s apart" if len(starts) == 2 else "")

        # The main client sends its share of the load: single requests and ToT tasks.
        sent = sorted(r["submit_time"] for r in records
                      if r["type"] in ("latency", "throughput") and r["submit_time"])
        target = float(rate) * len(trace) / (len(trace) + len(
            {r["collection_id"] for r in records if r["type"] == "deep_research"}))
        actual = len(trace) * (len(sent) - 1) / len(single) / (sent[-1] - sent[0]) \
            if len(sent) > 1 else 0
        check(actual >= 0.9 * target, f"{run}: the client kept up with the request rate",
              f"sent {actual:.2f} per second, target {target:.2f}")

        log = server.get((policy, rate), "")
        check(bool(log), f"{run}: server log present")
        check("Traceback" not in log, f"{run}: no server exceptions",
              f"{log.count('Traceback')} found")
        check("Too many open files" not in log, f"{run}: server never ran out of connections")
        frames = re.findall(r"GMAX frame: p=[\d.]+ window=\d+ process_list=\d+ preempted=(\d+)", log)
        if policy == "jitserve":
            check(bool(frames), f"{run}: scheduler frames logged",
                  f"{len(frames)} frames, {sum(map(int, frames))} GMAX preemptions")
            check("Online length refinement every 50 tokens" in log,
                  f"{run}: length refinement was on, at its default interval")
            failed = log.count("Length prediction failed")
            check(failed == 0, f"{run}: length predictions succeeded", f"{failed} failed")
            # A predictor left over from an earlier run answers from memory.
            check("Starting prediction server" in log, f"{run}: the length predictor started fresh")
        else:
            check(not frames, f"{run}: JITServe's scheduler is not in use")

    for rate in sorted({rate for _, rate in inputs}):
        same = [inputs[key] for key in inputs if key[1] == rate]
        # Failed requests have no prompt length, and are reported above.
        common = set.intersection(*(set(s) for s in same))
        check(bool(common) and all(s[i] == same[0][i] for s in same for i in common),
              f"{rate} RPS: every policy got the same prompts", f"{len(same)} policies")

    with (directory / "cpu.csv").open() as f:
        busiest = [float(r["busiest_thread_percent"]) for r in csv.DictReader(f)
                   if r["process"] == "server"]
    check(bool(busiest) and max(busiest) > 0, "CPU samples recorded for the server",
          f"{len(busiest)} samples, busiest thread peaks at {max(busiest, default=0):.0f}%")

    gpu = directory / "gpu.csv"
    if "gpu: none" in (directory / "environment.txt").read_text():
        print("SKIP  GPU samples: this run had no GPU")
    else:
        with gpu.open() as f:
            used = [float(r[1]) for r in csv.reader(f) if len(r) == 5 and r[1].strip().isdigit()]
        check(bool(used) and max(used) > 0, "GPU samples recorded",
              f"{len(used)} samples, peak use {max(used, default=0):.0f}%")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main(Path(sys.argv[1]), Path(sys.argv[2])) else 1)
