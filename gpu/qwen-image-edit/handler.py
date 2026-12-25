"""RunPod Serverless handler: Qwen-Image-Edit-2511 instruction-based image editing (Apache 2.0, Qwen),
sped up to 4 steps with the Qwen-Image-Edit-2511-Lightning LoRA (Apache 2.0, lightx2v).

Base weights (~58 GB bf16) are NOT in the image: the endpoint's "Model" field (RunPod cached models) is
set to Qwen/Qwen-Image-Edit-2511 and RunPod mounts it under /runpod-volume/huggingface-cache/hub.
The Lightning LoRA and the safety classifier are baked into the image (download.py). Needs an 80 GB GPU.

Input:  {"prompt": str, "image_urls": [1-3 URLs], "seed": int, "output_format": "jpeg" | "png"}
        The output keeps the aspect ratio of the LAST image, at about 1 megapixel.
Output: {"images": [{"url": "data:image/...;base64,...", "width", "height", "content_type"}],
         "seed": int, "has_nsfw_concepts": [bool], "timings": {...}}
        Images flagged by the safety classifier are replaced with a black image.
Bad input returns {"user_error": "..."} (shown to the customer).
"""
import base64
import io
import ipaddress
import math
import os
import random
import socket
import time
from urllib.parse import urljoin, urlparse

import requests
import runpod
import torch
from diffusers import FlowMatchEulerDiscreteScheduler, QwenImageEditPlusPipeline
from PIL import Image, ImageOps
from transformers import pipeline as hf_pipeline

MODEL_ID = os.environ.get("QWEN_EDIT_MODEL_ID", "Qwen/Qwen-Image-Edit-2511")
EXPECTED_REVISION = os.environ.get("QWEN_EDIT_MODEL_REVISION", "")
LORA_PATH = os.environ["QWEN_EDIT_LORA_PATH"]
CACHE_HUB = "/runpod-volume/huggingface-cache/hub"
SAFETY_MODEL_ID = os.environ["SAFETY_MODEL_ID"]
SAFETY_REVISION = os.environ["SAFETY_MODEL_REVISION"]
NSFW_THRESHOLD = float(os.environ.get("NSFW_THRESHOLD", "0.5"))
STEPS = 4  # what the Lightning LoRA was distilled for (with true CFG off)
MAX_IMAGES = 3
MAX_PROMPT = 1000
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_INPUT_PIXELS = 40_000_000  # refuse decompression bombs; the pipeline resizes to ~1 MP anyway
MAX_OUTPUT_BYTES = 8 * 1024 * 1024

# Scheduler settings from the Lightning reference script (distilled with shift=3)
LIGHTNING_SCHEDULER = {
    "base_image_seq_len": 256, "base_shift": math.log(3), "invert_sigmas": False,
    "max_image_seq_len": 8192, "max_shift": math.log(3), "num_train_timesteps": 1000,
    "shift": 1.0, "shift_terminal": None, "stochastic_sampling": False,
    "time_shift_type": "exponential", "use_beta_sigmas": False, "use_dynamic_shifting": True,
    "use_exponential_sigmas": False, "use_karras_sigmas": False,
}


def cached_model_path():
    """Find the snapshot RunPod's model cache mounted for MODEL_ID (standard HF cache layout)."""
    repo = os.path.join(CACHE_HUB, "models--" + MODEL_ID.replace("/", "--"))
    snaps = os.path.join(repo, "snapshots")
    if not os.path.isdir(snaps):
        raise RuntimeError(f"{MODEL_ID} is not in RunPod's model cache ({repo}). In the endpoint settings, set Model to {MODEL_ID}.")
    names = sorted(os.listdir(snaps))
    ref = os.path.join(repo, "refs", "main")
    rev = open(ref).read().strip() if os.path.exists(ref) else ""
    pick = rev if rev in names else names[0]
    if EXPECTED_REVISION and pick != EXPECTED_REVISION:
        print(f"WARNING: cached {MODEL_ID} revision {pick} differs from expected {EXPECTED_REVISION}", flush=True)
    return os.path.join(snaps, pick), pick


t_load = time.time()
model_dir, model_rev = cached_model_path()
pipe = QwenImageEditPlusPipeline.from_pretrained(
    model_dir, scheduler=FlowMatchEulerDiscreteScheduler.from_config(LIGHTNING_SCHEDULER),
    torch_dtype=torch.bfloat16, local_files_only=True,
).to("cuda")
pipe.load_lora_weights(LORA_PATH, adapter_name="lightning")
pipe.fuse_lora(lora_scale=1.0)  # merge once (on the GPU) so every step runs at full speed
pipe.unload_lora_weights()
pipe.set_progress_bar_config(disable=True)
safety = hf_pipeline("image-classification", model=SAFETY_MODEL_ID, revision=SAFETY_REVISION, device=0)
print(f"Qwen-Image-Edit-2511 {model_rev} + Lightning loaded in {time.time() - t_load:.1f}s", flush=True)


class UserError(Exception):
    pass


def assert_public(url: str) -> None:
    """Refuse URLs that resolve to private/internal addresses (SSRF)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UserError("image_urls must be http(s) URLs")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror:
        raise UserError("an image URL's host could not be resolved")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise UserError("image URLs must be publicly reachable")


def load_image(url: str, n: int) -> Image.Image:
    try:
        for _ in range(5):  # follow redirects by hand so every hop is checked
            assert_public(url)
            with requests.get(url, stream=True, timeout=30, allow_redirects=False) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                data = r.raw.read(MAX_IMAGE_BYTES + 1, decode_content=True)
                break
        else:
            raise UserError(f"image {n} redirected too many times")
    except requests.RequestException as e:
        raise UserError(f"Could not download image {n} ({e.__class__.__name__})")
    if len(data) > MAX_IMAGE_BYTES:
        raise UserError(f"image {n} is larger than 15 MB")
    try:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_INPUT_PIXELS:
            raise UserError(f"image {n} has more than 40 megapixels")
        img = ImageOps.exif_transpose(img)
        img.load()
    except UserError:
        raise
    except Exception:
        raise UserError(f"image {n} is not a readable image (use JPG, PNG or WEBP)")
    if "A" in img.getbands():  # flatten transparency onto white (cut-outs from background removal)
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.getchannel("A"))
        return bg
    return img.convert("RGB")


def encode(img: Image.Image, fmt: str):
    buf = io.BytesIO()
    if fmt == "png":
        img.save(buf, "PNG", compress_level=3)
        if buf.tell() <= MAX_OUTPUT_BYTES:
            return buf.getvalue(), "image/png"
        buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue(), "image/jpeg"


def handler(job):
    inp = job.get("input") or {}
    prompt = inp.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return {"user_error": "prompt is required"}
    if len(prompt) > MAX_PROMPT:
        return {"user_error": f"prompt must be at most {MAX_PROMPT} characters"}
    urls = inp.get("image_urls")
    if not isinstance(urls, list) or not 1 <= len(urls) <= MAX_IMAGES or not all(isinstance(u, str) for u in urls):
        return {"user_error": f"image_urls must be a list of 1 to {MAX_IMAGES} image URLs"}
    fmt = inp.get("output_format", "jpeg")
    if fmt not in ("jpeg", "png"):
        return {"user_error": "output_format must be jpeg or png"}
    try:
        seed = inp.get("seed")
        seed = random.randint(0, 2**32 - 1) if seed is None else int(seed)
    except (TypeError, ValueError):
        return {"user_error": "seed must be an integer"}
    if not 0 <= seed <= 2**32 - 1:
        return {"user_error": "seed must be between 0 and 4294967295"}

    t0 = time.time()
    try:
        images = [load_image(u, i + 1) for i, u in enumerate(urls)]
    except UserError as e:
        return {"user_error": str(e)}
    t1 = time.time()
    try:
        with torch.inference_mode():
            out = pipe(
                image=images, prompt=prompt.strip(), negative_prompt=" ", true_cfg_scale=1.0,
                num_inference_steps=STEPS, generator=torch.Generator("cuda").manual_seed(seed),
            ).images[0]
    finally:
        torch.cuda.empty_cache()
    t2 = time.time()

    scores = safety([out], top_k=None)[0]
    flagged = next((s["score"] for s in scores if s["label"] == "nsfw"), 0.0) >= NSFW_THRESHOLD
    if flagged:
        out = Image.new("RGB", out.size)
    data, ctype = encode(out, fmt)
    t3 = time.time()
    return {
        "images": [{"url": f"data:{ctype};base64," + base64.b64encode(data).decode(),
                    "width": out.width, "height": out.height, "content_type": ctype}],
        "seed": seed,
        "has_nsfw_concepts": [flagged],
        "timings": {"download": round(t1 - t0, 3), "inference": round(t2 - t1, 3), "safety_encode": round(t3 - t2, 3),
                    "steps": STEPS, "inputs": [f"{im.width}x{im.height}" for im in images], "model_revision": model_rev},
    }


runpod.serverless.start({"handler": handler})
