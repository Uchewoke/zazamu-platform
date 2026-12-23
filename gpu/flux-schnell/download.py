# Runs at image build time: bakes the (small, ungated) safety classifier into the image.
# FLUX weights are not baked in: they come from RunPod's model cache (see handler.py).
import os
from huggingface_hub import snapshot_download

snapshot_download(
    os.environ["SAFETY_MODEL_ID"],
    revision=os.environ["SAFETY_MODEL_REVISION"],
    allow_patterns=["config.json", "preprocessor_config.json", "model.safetensors"],
)
print("Safety classifier cached")
