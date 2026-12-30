"""Run one of JITServe's benchmark clients and save one JSON line per request.

    python tools/record_requests.py OUT.jsonl benchmark/benchmark_scheduler.py [client args]

The clients print rounded, partly aggregated results. This wraps the functions
that send requests and records what they return, so timing, requests and the
clients' own output stay the same. JITServe's code is not modified.

Fields: type, collection_id, stage_id, request_id, success, error, submit_time
and finish_time (Unix seconds), latency_s, ttft_s, tbt_s (every gap between
tokens), input_chars, slo_s (first token, per token, total), task_latency_s,
slo_met (the clients' own rule) and service_gain.

REAL_PROMPTS=1 makes the main client send the dataset's own prompts.

Both clients send each request at the time given by arrivals.py, for the load in
TOTAL_PROMPTS, DEEP_PROMPTS and TOTAL_RATE. This replaces only the clients' waiting
between requests.
"""
import asyncio
import json
import os
import runpy
import sys
import time
from functools import wraps
from pathlib import Path

from arrivals import arrivals

TYPES = {0: "latency", 1: "throughput", 2: "tree_of_thoughts"}


def run_with_real_prompts(script: Path) -> None:
    """Run the main client with the dataset's own prompts (its `trace_pattern=None`
    mode). The default mode generates prompts of the same lengths instead."""
    default = 'trace_pattern: Optional[str] = "hetero"'
    source = script.read_text()
    if source.count(default) != 1:
        sys.exit(f"{script}: can't find the prompt mode to change")
    source = source.replace(default, "trace_pattern: Optional[str] = None")
    exec(compile(source, str(script), "exec"),
         {"__name__": "__main__", "__file__": str(script)})


def follow(times: list):
    """A replacement for the clients' own arrival functions, which take the requests
    first and then their spacing settings."""
    async def send_on_time(requests, *_args, **_kwargs):
        if len(requests) != len(times):
            sys.exit(f"{len(requests)} requests, but {len(times)} arrival times")
        print("Using arrival times from the Azure trace.")
        start = time.perf_counter()
        for request, at in zip(requests, times):
            await asyncio.sleep(max(0, start + at - time.perf_counter()))
            yield request
    return send_on_time


def main() -> None:
    out_path, script = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
    sys.argv = [str(script), *sys.argv[3:]]
    # As if the client was run directly; its `trace` package shadows Python's.
    sys.path.insert(0, str(script.parent))
    from trace import client, client_deepresearch

    to_unix = time.time() - time.perf_counter()
    out = out_path.open("w", buffering=1)

    def write(output, kind, slo, met, task_latency, **extra) -> None:
        finished = output.request_finish_time
        out.write(json.dumps({
            "type": kind,
            "collection_id": output.collection_id,
            "stage_id": getattr(output, "stage_id", None),
            "request_id": getattr(output, "request_id", None),
            "success": output.success,
            "error": output.error,
            "submit_time": finished - output.request_latency + to_unix if finished else None,
            "finish_time": finished + to_unix if finished else None,
            "latency_s": output.request_latency,
            "ttft_s": output.request_ttft,
            "tbt_s": output.request_tbt,
            "input_chars": len(output.request_input),
            "slo_s": slo,
            "task_latency_s": task_latency,
            "slo_met": bool(output.success and met),
            "service_gain": output.request_service_gain,
            **extra}) + "\n")

    def record_main(send):
        @wraps(send)
        async def wrapper(request_info, *args, **kwargs):
            outputs = await send(request_info, *args, **kwargs)
            request, slo = request_info.request, request_info.slo_constraint
            kind = TYPES[int(request.request_type)]
            if not outputs:  # a failed Tree-of-Thoughts task returns nothing
                out.write(json.dumps({"type": kind, "collection_id": request.collection_id,
                                      "success": False, "slo_met": False,
                                      "error": "task failed"}) + "\n")
            for output in outputs:
                if output.request_type == 2:
                    met = output.finish_before_ddl
                else:
                    met = output.request_latency <= slo[2] or (
                        output.request_type == 0 and output.request_ttft <= slo[0]
                        and all(gap <= slo[1] for gap in output.request_tbt))
                write(output, kind, slo, met, output.task_latency or None)
            return outputs
        return wrapper

    def record_deep(send):
        @wraps(send)
        async def wrapper(collective_request, slo_constraint, *args, **kwargs):
            result = await send(collective_request, slo_constraint, *args, **kwargs)
            slo = [s * (result.collection_id % 4 + 1) for s in slo_constraint]
            met = result.success and (
                result.total_latency <= slo[2] * len(result.stage_outputs))
            for stage in result.stage_outputs:
                for output in stage.stage_outputs:
                    write(output, "deep_research", slo, met, result.total_latency)
            return result
        return wrapper

    main_times, deep_times = arrivals(int(os.environ["TOTAL_PROMPTS"]),
                                      int(os.environ["DEEP_PROMPTS"]),
                                      float(os.environ["TOTAL_RATE"]))
    client.get_request = follow(main_times)
    client_deepresearch.get_request_generator = follow(deep_times)
    client.send_request = record_main(client.send_request)
    client.send_collective_request = record_main(client.send_collective_request)
    client_deepresearch.send_deepresearch_collective_request = record_deep(
        client_deepresearch.send_deepresearch_collective_request)
    try:
        if os.environ.get("REAL_PROMPTS") == "1" and script.name == "benchmark_scheduler.py":
            run_with_real_prompts(script)
        else:
            runpy.run_path(str(script), run_name="__main__")
    finally:
        out.close()


if __name__ == "__main__":
    main()
