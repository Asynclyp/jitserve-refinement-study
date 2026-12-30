"""Record how busy the CPU is during a run, one CSV line per process per second.

    python tools/record_cpu.py <process group ID> > cpu.csv

A Python process does most of its work in one thread at a time, so a busiest
thread near 100% means that process is a bottleneck, however idle the other
cores are.
"""
import os
import sys
import time

import psutil

NAMES = {  # first match in the command line wins
    "benchmark_scheduler_deepresearch.py": "client_deepresearch",
    "benchmark_scheduler.py": "client_main",
    "jitserve.request_analyzer.prediction": "predictor",
    "jitserve.server": "server",
    "sim_server.py": "server",
}


def sample(group):
    """CPU seconds used so far by each thread of each process we care about."""
    times = {}
    for process in psutil.process_iter():
        try:
            if os.getpgid(process.pid) != group:
                continue
            command = process.cmdline()
            if not command or "python" not in command[0]:
                continue
            command = " ".join(command)
            name = next((n for key, n in NAMES.items() if key in command), None)
            if name:
                times[process.pid, name] = {
                    t.id: t.user_time + t.system_time for t in process.threads()}
        except (psutil.Error, ProcessLookupError):
            continue  # the process ended while we looked at it
    return times


def main():
    group = int(sys.argv[1])
    print("unix_time,process,pid,cpu_percent,busiest_thread_percent", flush=True)
    before, start = sample(group), time.time()
    while True:
        time.sleep(1)
        after, now = sample(group), time.time()
        for (pid, name), threads in after.items():
            old = before.get((pid, name))
            if old is None:
                continue
            used = [100 * (t - old.get(i, 0)) / (now - start) for i, t in threads.items()]
            print(f"{now:.2f},{name},{pid},{sum(used):.1f},{max(used):.1f}", flush=True)
        before, start = after, now


if __name__ == "__main__":
    main()
