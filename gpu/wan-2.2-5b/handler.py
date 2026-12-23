"""RunPod Serverless handler: Wan 2.2 TI2V-5B video generation (Apache 2.0, Wan-AI).

Text-to-video, or image-to-video when image_url is given. 720p, 24 fps, 2-5 s.
Weights are NOT in the image: the endpoint's "Model" field (RunPod cached models) is set to
Wan-AI/Wan2.2-TI2V-5B-Diffusers (ungated, no token needed). The safety classifier is baked in.

Input:  {"prompt": str, "image_url"?: str, "negative_prompt"?: str, "duration": 2-5,
         "aspect_ratio": "16:9"|"9:16"|"1:1" (text-to-video only; image-to-video follows the image),
         "num_inference_steps": 20-50, "seed"?: int}
Output: {"video": {"url": "data:video/mp4;base64,...", "content_type", "width", "height", "duration", "fps"},
         "seed": int, "has_nsfw_concepts": bool, "timings": {...}}
        If the safety classifier flags the video, "video" is null and has_nsfw_concepts is true.
Bad input (including a flagged input image) returns {"user_error": "..."}.
"""
import base64
import io
import ipaddress
import os
import random
import socket
import tempfile
import time
from urllib.parse import urljoin, urlparse

import imageio
import numpy as np
import requests
import runpod
import torch
from diffusers import AutoencoderKLWan, WanImageToVideoPipeline, WanPipeline
from PIL import Image, ImageOps
from transformers import pipeline as hf_pipeline

MODEL_ID = os.environ.get("WAN_MODEL_ID", "Wan-AI/Wan2.2-TI2V-5B-Diffusers")
EXPECTED_REVISION = os.environ.get("WAN_MODEL_REVISION", "")
CACHE_HUB = "/runpod-volume/huggingface-cache/hub"
SAFETY_MODEL_ID = os.environ["SAFETY_MODEL_ID"]
SAFETY_REVISION = os.environ["SAFETY_MODEL_REVISION"]
NSFW_THRESHOLD = float(os.environ.get("NSFW_THRESHOLD", "0.5"))

FPS = 24
MAX_AREA = 704 * 1280            # the 5B model's native 720p
ASPECTS = {"16:9": (1280, 704), "9:16": (704, 1280), "1:1": (960, 960)}
DEFAULT_NEGATIVE = ("blurry, low quality, distorted, deformed, watermark, text, subtitles, static, "
                    "overexposed, jpeg artifacts, extra fingers, bad anatomy")
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_OUTPUT_BYTES = 8 * 1024 * 1024   # MP4 before base64; re-encoded smaller if needed


def cached_model_path():
    repo = os.path.join(CACHE_HUB, "models--" + MODEL_ID.replace("/", "--"))
    snaps = os.path.join(repo, "snapshots")
    if not os.path.isdir(snaps):
        raise RuntimeError(f"{MODEL_ID} is not in RunPod's model cache ({repo}). Set the endpoint's Model field to {MODEL_ID}.")
    names = sorted(os.listdir(snaps))
    ref = os.path.join(repo, "refs", "main")
    rev = open(ref).read().strip() if os.path.exists(ref) else ""
    pick = rev if rev in names else names[0]
    if EXPECTED_REVISION and pick != EXPECTED_REVISION:
        print(f"WARNING: cached {MODEL_ID} revision {pick} differs from expected {EXPECTED_REVISION}", flush=True)
    return os.path.join(snaps, pick), pick


t_load = time.time()
model_dir, model_rev = cached_model_path()
vae = AutoencoderKLWan.from_pretrained(model_dir, subfolder="vae", torch_dtype=torch.float32, local_files_only=True)
t2v = WanPipeline.from_pretrained(model_dir, vae=vae, torch_dtype=torch.bfloat16, local_files_only=True).to("cuda")
# Image-to-video shares every module with text-to-video (no second copy in GPU memory)
i2v = WanImageToVideoPipeline.from_pretrained(
    model_dir, vae=vae, transformer=t2v.transformer, text_encoder=t2v.text_encoder, tokenizer=t2v.tokenizer,
    scheduler=t2v.scheduler, torch_dtype=torch.bfloat16, local_files_only=True,
).to("cuda")
vae.enable_tiling()  # bounds VAE decode memory at 720p x 121 frames
MOD = t2v.vae_scale_factor_spatial * t2v.transformer.config.patch_size[1]
safety = hf_pipeline("image-classification", model=SAFETY_MODEL_ID, revision=SAFETY_REVISION, device=0)
print(f"Wan 2.2 TI2V-5B {model_rev} loaded in {time.time() - t_load:.1f}s", flush=True)


class UserError(Exception):
    pass


def assert_public(url: str) -> None:
    """Refuse URLs that resolve to private/internal addresses (SSRF)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UserError("image_url must be an http(s) URL")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror:
        raise UserError("image_url host could not be resolved")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise UserError("image_url must be publicly reachable")


def load_image(url: str) -> Image.Image:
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
            raise UserError("image_url redirected too many times")
    except requests.RequestException as e:
        raise UserError(f"Could not download image_url ({e.__class__.__name__})")
    if len(data) > MAX_IMAGE_BYTES:
        raise UserError("Image is larger than 15 MB")
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except Exception:
        raise UserError("image_url is not a readable image (use JPG, PNG or WEBP)")
    return img


def fit_720p(img: Image.Image) -> Image.Image:
    aspect = img.height / img.width
    h = round(np.sqrt(MAX_AREA * aspect)) // MOD * MOD
    w = round(np.sqrt(MAX_AREA / aspect)) // MOD * MOD
    return img.resize((max(w, MOD), max(h, MOD)), Image.LANCZOS)


def nsfw(images) -> bool:
    for scores in safety(images, top_k=None):
        if next((s["score"] for s in scores if s["label"] == "nsfw"), 0.0) >= NSFW_THRESHOLD:
            return True
    return False


def encode_mp4(frames) -> bytes:
    """H.264 MP4 that plays in browsers; re-encode at lower quality until it fits the payload cap."""
    arr = [(np.clip(f, 0, 1) * 255).astype(np.uint8) if f.dtype != np.uint8 else f for f in frames]
    for crf in (20, 26, 32):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp:
            w = imageio.get_writer(tmp.name, fps=FPS, codec="libx264", macro_block_size=1,
                                   ffmpeg_params=["-crf", str(crf), "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart"])
            for f in arr:
                w.append_data(f)
            w.close()
            data = open(tmp.name, "rb").read()
        if len(data) <= MAX_OUTPUT_BYTES:
            return data
    return data


def handler(job):
    inp = job.get("input") or {}
    prompt = inp.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return {"user_error": "prompt is required"}
    try:
        duration = int(inp.get("duration", 5))
        steps = int(inp.get("num_inference_steps", 40))
        seed = inp.get("seed")
        seed = random.randint(0, 2**32 - 1) if seed is None else int(seed)
    except (TypeError, ValueError):
        return {"user_error": "duration, num_inference_steps and seed must be integers"}
    if not 2 <= duration <= 5:
        return {"user_error": "duration must be 2 to 5 seconds"}
    if not 20 <= steps <= 50:
        return {"user_error": "num_inference_steps must be 20 to 50"}
    if not 0 <= seed <= 2**32 - 1:
        return {"user_error": "seed must be between 0 and 4294967295"}
    negative = inp.get("negative_prompt") or DEFAULT_NEGATIVE
    num_frames = FPS * duration + 1  # model wants 4n+1 frames

    t0 = time.time()
    image = None
    if inp.get("image_url"):
        try:
            image = fit_720p(load_image(str(inp["image_url"])))
        except UserError as e:
            return {"user_error": str(e)}
        if nsfw([image]):
            return {"user_error": "The input image was blocked by the safety filter"}
        width, height = image.size
    else:
        aspect = inp.get("aspect_ratio", "16:9")
        if aspect not in ASPECTS:
            return {"user_error": f"aspect_ratio must be one of {', '.join(ASPECTS)}"}
        width, height = ASPECTS[aspect]
    t1 = time.time()

    common = dict(prompt=prompt, negative_prompt=negative, height=height, width=width, num_frames=num_frames,
                  guidance_scale=5.0, num_inference_steps=steps, generator=torch.Generator("cuda").manual_seed(seed))
    with torch.inference_mode():
        frames = (i2v(image=image, **common) if image is not None else t2v(**common)).frames[0]
    t2 = time.time()

    # Check a few frames (start, middle, end) for unsafe content
    picks = [frames[0], frames[len(frames) // 2], frames[-1]]
    flagged = nsfw([Image.fromarray((np.clip(f, 0, 1) * 255).astype(np.uint8) if f.dtype != np.uint8 else f) for f in picks])
    t3 = time.time()
    timings = {"download": round(t1 - t0, 3), "inference": round(t2 - t1, 3), "safety": round(t3 - t2, 3),
               "frames": num_frames, "steps": steps, "size": f"{width}x{height}", "mode": "i2v" if image is not None else "t2v",
               "model_revision": model_rev}
    if flagged:
        return {"video": None, "seed": seed, "has_nsfw_concepts": True, "timings": timings}

    mp4 = encode_mp4(frames)
    timings["encode"] = round(time.time() - t3, 3)
    timings["mp4_bytes"] = len(mp4)
    return {
        "video": {"url": "data:video/mp4;base64," + base64.b64encode(mp4).decode(), "content_type": "video/mp4",
                  "width": width, "height": height, "duration": duration, "fps": FPS},
        "seed": seed,
        "has_nsfw_concepts": False,
        "timings": timings,
    }


runpod.serverless.start({"handler": handler})
