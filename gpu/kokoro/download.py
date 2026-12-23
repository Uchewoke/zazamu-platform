# Runs at image build time: bakes Kokoro's weights and English voices into the image (pinned revision).
import os
from huggingface_hub import snapshot_download

snapshot_download(
    os.environ.get("KOKORO_MODEL_ID", "hexgrad/Kokoro-82M"),
    revision=os.environ["KOKORO_MODEL_REVISION"],
    allow_patterns=["config.json", "kokoro-v1_0.pth", "voices/af_*.pt", "voices/am_*.pt", "voices/bf_*.pt", "voices/bm_*.pt"],
)
print("Kokoro weights and voices cached")
