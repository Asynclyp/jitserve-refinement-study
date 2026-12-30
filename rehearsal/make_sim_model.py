"""Make a stand-in model directory for rehearsals, without Hugging Face access.

It holds a small tokenizer trained on traces/lmsys.json and a config with
Llama-3.1-8B's shape, but no weights: sim_server.py never runs the model.

    python rehearsal/make_sim_model.py /tmp/sim-llama
    REHEARSE=1 NUM_PROMPTS=300 MODEL=/tmp/sim-llama bash run_baseline.sh

The directory name must contain "llama", which selects the prompt format.
"""
import json
import sys
from pathlib import Path

from tokenizers import Tokenizer, decoders, models, pre_tokenizers, trainers
from transformers import PreTrainedTokenizerFast

ROOT = Path(__file__).resolve().parents[1] / "JITServe"
CONFIG = {
    "architectures": ["LlamaForCausalLM"], "model_type": "llama",
    "hidden_size": 4096, "intermediate_size": 14336, "num_hidden_layers": 32,
    "num_attention_heads": 32, "num_key_value_heads": 8, "vocab_size": 128256,
    "max_position_embeddings": 131072, "rms_norm_eps": 1e-5,
    "torch_dtype": "bfloat16", "bos_token_id": 0, "eos_token_id": 1,
}


def main(directory: Path) -> None:
    if "llama" not in directory.name.lower():
        sys.exit('The directory name must contain "llama".')
    requests = json.loads((ROOT / "traces" / "lmsys.json").read_text())
    tokenizer = Tokenizer(models.BPE())
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()
    tokenizer.train_from_iterator(
        (r["prompt"] + r["output"] for r in requests),
        trainers.BpeTrainer(
            vocab_size=20000, special_tokens=["<|begin_of_text|>", "<|eot_id|>"],
            initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
            show_progress=False))
    PreTrainedTokenizerFast(
        tokenizer_object=tokenizer, bos_token="<|begin_of_text|>",
        eos_token="<|eot_id|>").save_pretrained(directory)
    (directory / "config.json").write_text(json.dumps(CONFIG, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
