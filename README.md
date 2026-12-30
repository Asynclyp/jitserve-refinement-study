# JITServe refinement study

A personal study of [JITServe](https://github.com/UIUC-MLSys/JITServe) (NSDI '26,
[paper](https://arxiv.org/abs/2504.20068)), a scheduler for LLM serving that prioritizes
requests by their latency targets and an estimate of how long each response will be.

JITServe refines that estimate while a response is being generated. I want to understand
how much this refinement helps, and how often it is worth doing.

**Status:** setting up the baseline, JITServe against vLLM's default scheduling. No
results yet.

## What is here

| Path | Contents |
|---|---|
| `JITServe/` | The authors' repository, as a git submodule at a fixed commit |
| `patches/` | The one change made to JITServe's code, described below |
| `setup.sh` | Gets JITServe, applies the patch and installs it |
| `run_baseline.sh`, `run_all.sh` | Run the baseline at one load, or the whole set |
| `tools/` | Record each request, check that a run is complete, and summarize it |
| `rehearsal/` | Test the setup without a GPU |

## Baseline settings

Runs use JITServe's own load-sweep script, `scripts/e2e/benchmark_rps.sh`. Each run saves
the exact script it used and how that differs from the original.

| Setting | Value |
|---|---|
| Model and GPU | Llama 3.1 8B Instruct on one A100 |
| Systems | JITServe, and vLLM's default first-come-first-served scheduling |
| Load | 3, 4.5 and 6 requests per second, with 6 repeated in the opposite order |
| Requests | JITServe's default mix, 3,000 per run: 1,400 latency-sensitive, 1,400 throughput-oriented and 200 multi-call tasks, which each send several requests |
| Prompts | The text of the LMSYS-Chat prompts included with JITServe |
| Response lengths | Each response stops at the length recorded in the dataset, as in JITServe's benchmark |
| Arrivals | Bursty arrivals from the BurstGPT trace included with JITServe, scaled to each load |
| Latency targets | JITServe's defaults: 0.8 s to the first token, 0.08 s per token and 8 s in total, multiplied by 1 to 4 depending on the request. Multi-call tasks get longer in total |
| Length refinement | JITServe's default mode, every 50 tokens |
| Multi-call deadlines | JITServe's default: a built-in split of the deadline between a task's stages, then matching against finished tasks once 100 have finished. That is late in a run of this size, so most calls use the built-in split |

Two of these are options I turned on. By default, the benchmark client replaces each
prompt with generated text of the same length, and spaces arrivals nearly evenly. I use
the original text because the length predictor reads it, and bursty arrivals because they
are closer to real traffic.

JITServe runs with its default refinement mode, which updates the length estimate from
the number of tokens generated. The paper describes re-predicting from the generated
text, available as `--refine-mode literal`.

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
bash run_all.sh          # 8 runs, about 2.5 hours
```

Results go to `results/raw/`. Each run ends with a summary table and a list of checks, for
example that every request finished and that both systems received the same prompts.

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
Lee and Fan Lai. This is an independent project and is not affiliated with the authors.
The code here was written with help from Claude Code and is under the Apache 2.0 license.
