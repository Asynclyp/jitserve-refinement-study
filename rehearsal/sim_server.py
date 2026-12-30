"""JITServe's real server and scheduler on a simulated GPU.

Only the model executor is replaced. Each engine step sleeps for a modelled
duration and returns arbitrary tokens. Outputs still have the right lengths,
because the benchmark sends each request's target length and vLLM stops there.

This checks the setup and shows scheduler behaviour. The step times below are
rough guesses for an A100, not measurements, so its numbers aren't results.
It takes the same flags as `python -m jitserve.server`.
"""
import asyncio
import os
import runpy
import sys
import time

from vllm.engine.async_llm_engine import AsyncLLMEngine
from vllm.executor.executor_base import ExecutorAsyncBase
from vllm.model_executor.layers.sampler import SamplerOutput
from vllm.sequence import (CompletionSequenceGroupOutput, Logprob,
                           SequenceOutput)

STEP_BASE_S = float(os.environ.get("SIM_STEP_BASE_MS", 9)) / 1e3
DECODE_S = float(os.environ.get("SIM_DECODE_MS", 0.07)) / 1e3   # per running sequence
PREFILL_S = float(os.environ.get("SIM_PREFILL_MS", 0.1)) / 1e3  # per prompt token
GPU_BLOCKS = int(os.environ.get("SIM_GPU_BLOCKS", 27000))       # ~54 GB of KV cache


class SimExecutor(ExecutorAsyncBase):
    uses_ray = False

    def _init_executor(self) -> None:
        self._token = 1000

    def determine_num_available_blocks(self):
        # Llama-3.1-8B: 32 layers x 2 x 8 KV heads x 128 dims x 2 bytes per token.
        block_bytes = 32 * 2 * 8 * 128 * 2 * self.cache_config.block_size
        return GPU_BLOCKS, int(self.cache_config.swap_space_bytes // block_bytes)

    def initialize_cache(self, num_gpu_blocks, num_cpu_blocks) -> None:
        pass

    def _run(self, request):
        duration, outputs = STEP_BASE_S, []
        for group in request.seq_group_metadata_list:
            tokens = group.token_chunk_size  # 1 for a decode step
            duration += PREFILL_S * tokens if tokens > 1 else DECODE_S
            samples = []
            if group.do_sample:
                for seq_id in group.seq_data:
                    self._token = 1000 + (self._token - 999) % 5000
                    samples.append(SequenceOutput(
                        seq_id, self._token, {self._token: Logprob(0.0)}))
            outputs.append(CompletionSequenceGroupOutput(samples, None))
        return duration, [SamplerOutput(outputs=outputs)]

    def execute_model(self, execute_model_req):
        duration, outputs = self._run(execute_model_req)
        time.sleep(duration)
        return outputs

    async def execute_model_async(self, execute_model_req):
        duration, outputs = self._run(execute_model_req)
        await asyncio.sleep(duration)
        return outputs

    def check_health(self) -> None:
        pass

    def _unsupported(self, *args):
        raise NotImplementedError

    add_lora = remove_lora = pin_lora = list_loras = _unsupported
    add_prompt_adapter = remove_prompt_adapter = _unsupported
    pin_prompt_adapter = list_prompt_adapters = _unsupported


if __name__ == "__main__":
    AsyncLLMEngine._get_executor_cls = classmethod(lambda cls, config: SimExecutor)
    sys.argv += ["--device", "cpu", "--swap-space", "1"]  # nothing is really swapped
    if not os.path.isdir("assets/qrf/qrf_model"):
        print("REHEARSAL: no QRF model found, using true output lengths instead",
              flush=True)
        sys.argv += ["--disable-prediction"]
    runpy.run_module("jitserve.server", run_name="__main__", alter_sys=True)
