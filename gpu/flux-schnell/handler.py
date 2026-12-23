"""RunPod Serverless handler: FLUX.1 [schnell] text-to-image (Apache 2.0, black-forest-labs).

Weights are NOT in the image: the endpoint's "Model" field (RunPod cached models) is set to
black-forest-labs/FLUX.1-schnell with a Hugging Face token, and RunPod mounts the cache at
/runpod-volume/huggingface-cache/hub. The safety classifier is baked into the image.

Input:  {"prompt": str, "image_size": preset | {"width","height"}, "num_images": 1-4,
         "num_inference_steps": 1-12, "seed": int}
Output: {"images": [{"url": "data:image/jpeg;base64,...", "width", "height", "content_type"}],
         "seed": int, "has_nsfw_concepts": [bool], "timings": {...}}
        Images flagged by the safety classifier are replaced with a black image.
Bad input returns {"user_error": "..."} (shown to the customer).
"""
import base64
import io
import os
import random
import time

import runpod
import torch
from diffusers import FluxPipeline
from PIL import Image
from transformers import pipeline as hf_pipeline

MODEL_ID = os.environ.get("FLUX_MODEL_ID", "black-forest-labs/FLUX.1-schnell")
EXPECTED_REVISION = os.environ.get("FLUX_MODEL_REVISION", "")
CACHE_HUB = "/runpod-volume/huggingface-cache/hub"
SAFETY_MODEL_ID = os.environ["SAFETY_MODEL_ID"]
SAFETY_REVISION = os.environ["SAFETY_MODEL_REVISION"]
NSFW_THRESHOLD = float(os.environ.get("NSFW_THRESHOLD", "0.5"))

SIZE_PRESETS = {  # same presets the platform prices by (app/lib/models.ts)
    "square_hd": (1024, 1024), "square": (512, 512),
    "portrait_4_3": (768, 1024), "portrait_16_9": (576, 1024),
    "landscape_4_3": (1024, 768), "landscape_16_9": (1024, 576),
}


def cached_model_path():
    """Find the snapshot RunPod's model cache mounted for MODEL_ID (standard HF cache layout)."""
    repo = os.path.join(CACHE_HUB, "models--" + MODEL_ID.replace("/", "--"))
    snaps = os.path.join(repo, "snapshots")
    if not os.path.isdir(snaps):
        raise RuntimeError(
            f"{MODEL_ID} is not in RunPod's model cache ({repo}). In the endpoint settings, set Model to "
            f"{MODEL_ID} and add a Hugging Face token that has accepted the model's terms."
        )
    names = sorted(os.listdir(snaps))
    ref = os.path.join(repo, "refs", "main")
    rev = open(ref).read().strip() if os.path.exists(ref) else ""
    pick = rev if rev in names else names[0]
    if EXPECTED_REVISION and pick != EXPECTED_REVISION:
        print(f"WARNING: cached {MODEL_ID} revision {pick} differs from expected {EXPECTED_REVISION}", flush=True)
    return os.path.join(snaps, pick), pick


t_load = time.time()
model_dir, model_rev = cached_model_path()
pipe = FluxPipeline.from_pretrained(model_dir, torch_dtype=torch.bfloat16, local_files_only=True).to("cuda")
safety = hf_pipeline("image-classification", model=SAFETY_MODEL_ID, revision=SAFETY_REVISION, device=0)
print(f"FLUX.1 [schnell] {model_rev} loaded in {time.time() - t_load:.1f}s", flush=True)


def dims(size):
    if isinstance(size, str):
        if size not in SIZE_PRESETS:
            raise ValueError(f"image_size must be one of {', '.join(SIZE_PRESETS)} or {{width, height}}")
        return SIZE_PRESETS[size]
    if isinstance(size, dict):
        w, h = int(size.get("width", 0)), int(size.get("height", 0))
        if not (256 <= w <= 2048 and 256 <= h <= 2048):
            raise ValueError("width and height must be between 256 and 2048")
        return w // 16 * 16, h // 16 * 16  # FLUX works in 16-pixel blocks
    raise ValueError("invalid image_size")


def handler(job):
    inp = job.get("input") or {}
    prompt = inp.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return {"user_error": "prompt is required"}
    try:
        width, height = dims(inp.get("image_size", "landscape_4_3"))
        n = int(inp.get("num_images", 1))
        steps = int(inp.get("num_inference_steps", 4))
        seed = inp.get("seed")
        seed = random.randint(0, 2**32 - 1) if seed is None else int(seed)
    except (TypeError, ValueError) as e:
        return {"user_error": str(e)}
    if not 1 <= n <= 4:
        return {"user_error": "num_images must be 1 to 4"}
    if not 1 <= steps <= 12:
        return {"user_error": "num_inference_steps must be 1 to 12"}
    if not 0 <= seed <= 2**32 - 1:
        return {"user_error": "seed must be between 0 and 4294967295"}

    t0 = time.time()
    with torch.inference_mode():
        images = pipe(
            prompt=prompt, width=width, height=height, num_images_per_prompt=n,
            num_inference_steps=steps, guidance_scale=0.0, max_sequence_length=256,
            generator=torch.Generator("cuda").manual_seed(seed),
        ).images
    t1 = time.time()

    flags = []
    for scores in safety(images, top_k=None):
        nsfw = next((s["score"] for s in scores if s["label"] == "nsfw"), 0.0)
        flags.append(nsfw >= NSFW_THRESHOLD)
    t2 = time.time()

    out = []
    for img, flagged in zip(images, flags):
        if flagged:
            img = Image.new("RGB", img.size)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=92)
        out.append({
            "url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(),
            "width": img.width, "height": img.height, "content_type": "image/jpeg",
        })
    return {
        "images": out,
        "seed": seed,
        "has_nsfw_concepts": flags,
        "timings": {"inference": round(t1 - t0, 3), "safety": round(t2 - t1, 3), "steps": steps, "model_revision": model_rev},
    }


runpod.serverless.start({"handler": handler})
