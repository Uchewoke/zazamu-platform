# Runs at image build time: bakes in the Lightning 4-step LoRA (0.85 GB, pinned) and the safety classifier.
# The Qwen-Image-Edit-2511 base weights are not baked in: they come from RunPod's model cache (see handler.py).
import os
import shutil
from huggingface_hub import hf_hub_download, snapshot_download
from safetensors import safe_open

path = hf_hub_download(
    os.environ["QWEN_EDIT_LORA_REPO"], os.environ["QWEN_EDIT_LORA_FILE"],
    revision=os.environ["QWEN_EDIT_LORA_REVISION"],
)
dest = os.environ["QWEN_EDIT_LORA_PATH"]
os.makedirs(os.path.dirname(dest), exist_ok=True)
shutil.copyfile(path, dest)
with safe_open(dest, "pt") as f:
    n = len(list(f.keys()))
assert n > 100, f"LoRA file looks wrong ({n} tensors)"
print(f"Lightning LoRA cached at {dest} ({n} tensors)")

snapshot_download(
    os.environ["SAFETY_MODEL_ID"],
    revision=os.environ["SAFETY_MODEL_REVISION"],
    allow_patterns=["config.json", "preprocessor_config.json", "model.safetensors"],
)
print("Safety classifier cached")
