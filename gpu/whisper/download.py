# Runs at image build time: bakes Whisper large-v3-turbo into the image (pinned revision), then loads it once
# so a broken model or library combination fails the build, not the endpoint.
import os

from huggingface_hub import snapshot_download

d = snapshot_download(
    os.environ.get("WHISPER_MODEL_ID", "openai/whisper-large-v3-turbo"),
    revision=os.environ["WHISPER_MODEL_REVISION"],
    allow_patterns=["*.json", "*.txt", "model.safetensors"],
)

from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor  # noqa: E402

AutoProcessor.from_pretrained(d)
m = AutoModelForSpeechSeq2Seq.from_pretrained(d, low_cpu_mem_usage=True)
assert hasattr(m, "detect_language"), "transformers is too old for Whisper language detection"
print(f"Whisper cached and loadable ({len(m.generation_config.lang_to_id)} languages)")
