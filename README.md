# Study of response-length estimate refinement in JITServe

A personal study of [JITServe](https://github.com/UIUC-MLSys/JITServe) (NSDI '26,
[paper](https://arxiv.org/abs/2504.20068)), a scheduler for LLM serving that prioritizes
requests by their latency targets and an estimate of how long each response will be.

JITServe refines that estimate while a response is being generated. I want to understand
how much this refinement helps, and how often it is worth doing.

**Status:** the baseline is done: JITServe against vLLM's default scheduling at three
loads. Next is the refinement study.

## Baseline results

| Requests/s | JITServe goodput | vLLM goodput | JITServe vs vLLM | On time, JITServe | On time, vLLM |
|---|---|---|---|---|---|
| 3 | 6,048 | 5,836 | 1.04x | 68% | 66% |
| 4.5 | 4,103 | 1,771 | 2.32x | 52% | 18% |
| 6 | 3,253 | 1,045 | 3.11x | 45% | 11% |
| 6, repeated | 3,183 | 1,041 | 3.06x | 45% | 11% |

Goodput is JITServe's own token score per second: a request's prompt tokens plus 8 times
its output tokens, counting only what was on time. "On time" is the share of the 2,800
single requests that met their latency target.

- **At 3 requests per second, the two are about equal.** The server nearly keeps up with
  the load, so there is little waiting for a scheduler to reorder.
- **At 4.5 and 6, the server is overloaded and JITServe leads.** It serves about 73% and
  52% of the load as it arrives, with either system. At 6, the median latency-sensitive
  request gets its first token after 0.3 s with JITServe and about 120 s with vLLM.
- **Multi-call tasks follow the same pattern.** At 3, 83% of Tree-of-Thoughts tasks were on
  time with JITServe and 84% with vLLM. At 6, it was 18% to 19% against 11%. Deep-research
  tasks were rarely on time at 6 with either system (4% to 5% against 1%).

The ranking and the trend agree with the paper: JITServe is ahead, and the gap opens as load
grows. The sizes aren't directly comparable, because the setups differ (see
[Differences from the paper](#differences-from-the-paper)).

Each result is one run on one machine, and 6 requests per second was run twice. The GPU was
only about 35% to 55% busy on average, so the server's CPU work was probably a limit for
both systems, and absolute numbers will differ on other machines. JITServe also splits long
prompts into chunks and vLLM doesn't here, so scheduling may not explain the whole lead.
Each run's summary, checks and settings are in [`results/`](results/).

## What is here

| Path | Contents |
|---|---|
| `JITServe/` | The authors' repository, as a git submodule at a fixed commit |
| `patches/` | The one change made to JITServe's code, described below |
| `setup.sh` | Gets JITServe, applies the patch and installs it |
| `run_baseline.sh`, `run_all.sh` | Run the baseline at one load, or the whole set |
| `tools/` | Record each request, check that a run is complete, and summarize it |
| `results/` | Summary, checks and settings of each run |
| `traces/` | Request arrival times, from Microsoft's Azure trace |
| `rehearsal/` | Test the setup without a GPU |

## Baseline settings

Runs use JITServe's own load-sweep script, `scripts/e2e/benchmark_rps.sh`. Each run saves
the exact script it used and how that differs from the original.

| Setting | Value |
|---|---|
| Model and GPU | Llama 3.1 8B Instruct on one A100 |
| Systems | JITServe, and vLLM's default first-come-first-served scheduling. JITServe splits long prompts into chunks, with at most 512 tokens per step, and vLLM processes them whole |
| Requests running at once | At most 128 for both systems. JITServe selects a window of 32 at a time |
| Load | 3, 4.5 and 6 requests per second, with 6 repeated in the opposite order |
| Requests | JITServe's default mix, 3,000 per run: 1,400 latency-sensitive, 1,400 throughput-oriented and 200 multi-call tasks, which each send several requests |
| Prompts | The LMSYS-Chat prompts included with JITServe, as stored there: line breaks and many non-English characters are written as codes such as `\n` and `\u4f60` |
| Response lengths | Each response stops at the length recorded in the dataset, as in JITServe's benchmark. The limit is 1,024 tokens, or 256 for each request in a Tree-of-Thoughts task (half of the multi-call tasks) |
| Arrivals | The first 3,000 timestamps of Microsoft's [Azure LLM inference trace 2023](traces/README.md) (conversation), scaled evenly to each load. The original rate over that part is 4.8 requests per second |
| Latency targets | JITServe's defaults: 0.8 s to the first token, 0.08 s per token and 8 s in total, multiplied by 1 to 4 depending on the request. Multi-call tasks get longer in total |
| Length refinement | JITServe's default mode, every 50 tokens |
| Multi-call deadlines | JITServe's default: a built-in split of the deadline between a task's stages, then matching against finished tasks once 100 have finished. That is late in a run of this size, so most calls use the built-in split |

Two of these differ from the benchmark's defaults. By default, the main client replaces
each prompt with generated text of the same length, and both clients space arrivals nearly
evenly. I use the dataset's prompts because the length predictor reads them, and the Azure
trace because it records real traffic. The arrivals replace only the clients' waiting
between requests, from outside JITServe's code (`tools/arrivals.py`). The two clients share
one list of arrivals, so together they follow the trace.

### Differences from the paper

The baseline follows the released code and its defaults, which differ in places from the
setup in the paper ([v3](https://arxiv.org/abs/2504.20068v3)). They are listed here so that
results are read with them in mind.

| | Paper | This baseline |
|---|---|---|
| Hardware and models | 16 A100 GPUs, four models | One A100, Llama 3.1 8B |
| Latency targets | About 2 s to the first token and 100 ms per token, 20 s in total, or 20 s per stage for multi-call tasks | 0.8 s, 80 ms and 8 s (8 s per stage), multiplied by 1 to 4 |
| Length refinement | Predicts again from the prompt and the text generated so far (`--refine-mode literal`) | The default mode keeps the first prediction and rules out lengths already passed, so the estimate can rise but not fall |
| Arrivals | Microsoft's LLM serving trace | Microsoft's public Azure trace from 2023. The paper doesn't say which trace it used |
| Requests that wait too long | Dropped after a waiting time, for example 5 s | Not dropped (the default) |
| Scheduling between frames | Updates happen once per frame, for example every 50 steps | Request selection and preemption happen every 50 steps. Free places are filled at every step, in priority order |
| Selection window | The batch size | 32, with up to 128 requests running |
| Bonus for waiting requests | A small constant per frame | 0 (the default) |
| Multi-call tasks | Deep research is modeled as multi-call. The paper also uses agentic code generation and math reasoning (citing Tree-of-Thoughts), without saying whether those are multi-call. | Half deep research, half Tree-of-Thoughts |
| Run length | At least one hour and 10,000 requests, averaged over five runs | 3,000 requests, 8 to 17 minutes of arrivals, with 6 requests per second run twice |

### Change to JITServe's code

`patches/stream-final-only.patch` adds an 11-line option, `--stream-final-only`. By
default, the server sends the prompt and all output so far again with every new token. The
benchmark clients use only the last message, so with this option the server sends only
that one. Token times are still recorded on the server. Both systems run with the option
on.

## Running it

This needs one A100, CUDA 12, [uv](https://docs.astral.sh/uv/) and access to
[Llama 3.1 8B Instruct](https://huggingface.co/meta-llama/Llama-3.1-8B-Instruct).

```bash
huggingface-cli login
bash setup.sh
bash run_all.sh pilot    # one short run of each system, to check the setup
bash run_all.sh          # 8 runs, about 3 to 4 hours
```

Results go to `results/raw/`. Each run ends with a summary table and a list of checks, for
example that every request finished, that both systems received the same prompts and that
both clients followed the Azure trace. A failed check is reported at the end and doesn't
stop the other runs.

To test the setup without a GPU, `rehearsal/` runs JITServe's real server and scheduler
with a simulated GPU. Its numbers are not results.

### Updating JITServe

```bash
cd JITServe
git stash                 # set the patch aside
git fetch origin
git checkout <commit>
git stash pop             # put it back
cd ..
git add JITServe && git commit -m "Update JITServe"
```

If the patch needed changes, save it again before committing:
`git -C JITServe diff > patches/stream-final-only.patch`.

## Credits

JITServe is by Wei Zhang, Zhiyu Wu, Yi Mu, Rui Ning, Banruo Liu, Nikhil Sarda, Myungjin
Lee and Fan Lai. Arrival times come from Microsoft's Azure LLM inference trace 2023
([CC-BY 4.0](https://github.com/Azure/AzurePublicDataset/blob/master/LICENSE)), released
with the Splitwise paper by Patel et al., ISCA 2024 (see [traces](traces/README.md)). This
is an independent project and is not affiliated with the authors. The code here was written with help from Claude Code and is under the Apache 2.0 license,
except for the trace.
