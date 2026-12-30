"""When each request is sent: arrival times from Microsoft's Azure trace.

A run of N requests uses the first N timestamps, stretched or squeezed evenly so that
they last N / rate seconds. Nothing else in the trace is used.

JITServe sends the load from two clients: a main one, and one for deep-research tasks.
They share this one list of arrivals. The deep-research client takes evenly spaced
entries (every 30th in a full run) and the main client takes the rest, so together they
follow the trace.
"""
import csv
import hashlib
from datetime import datetime
from pathlib import Path

TRACE = Path(__file__).resolve().parents[1] / "traces" / "AzureLLMInferenceTrace_conv.csv"
SHA256 = "2f1e5b666d4e3055fdbba98598ce2ec307767b9064e03e2fa46676dbcc7d0bf8"


def arrivals(total: int, deep: int, rate: float) -> tuple:
    """Send times in seconds from the start: (main client, deep-research client)."""
    data = TRACE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError(f"{TRACE} is not the original file")
    stamps = [row["TIMESTAMP"] for row in csv.DictReader(data.decode().splitlines())][:total]
    if len(stamps) < total:
        raise ValueError(f"The trace has only {len(stamps)} requests, not {total}")
    # The trace has 7 decimals, and Python reads 6.
    times = [datetime.strptime(s[:26], "%Y-%m-%d %H:%M:%S.%f") for s in stamps]
    seconds = [(t - times[0]).total_seconds() for t in times]
    scale = total / rate / seconds[-1]
    main, deep_times = [], []
    for i, second in enumerate(seconds):
        is_deep = (i + 1) * deep // total > i * deep // total
        (deep_times if is_deep else main).append(second * scale)
    return main, deep_times
