"""RunPod Serverless handler: BiRefNet background removal.

Input:  {"image_url": "https://..."}
Output: {"image": {"url": "data:image/png;base64,...", "content_type", "width", "height"}, "timings": {...}}
        The platform worker uploads the data URL to our storage, so this GPU worker needs no storage keys.
Bad input returns {"user_error": "..."} (shown to the customer). Crashes fail the job (customer sees a generic error).
"""
import base64
import io
import ipaddress
import os
import socket
import time
from urllib.parse import urljoin, urlparse

import requests
import runpod
import torch
from PIL import Image, ImageOps
from torchvision import transforms
from transformers import AutoModelForImageSegmentation

MODEL_ID = os.environ.get("MODEL_ID", "ZhengPeng7/BiRefNet")
SIZE = 1024                      # BiRefNet's training resolution
MAX_SIDE = 2048                  # larger inputs are downscaled first
MAX_BYTES = 15 * 1024 * 1024     # input download cap
MAX_OUTPUT_BYTES = 8 * 1024 * 1024  # PNG size before base64 (~11 MB encoded)

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
torch.set_float32_matmul_precision("high")

# Loaded once per worker (cold start), reused for every job
model = AutoModelForImageSegmentation.from_pretrained(MODEL_ID, revision=os.environ["MODEL_REVISION"], trust_remote_code=True)
model.to(DEVICE).eval()
if DEVICE == "cuda":
    model.half()

to_tensor = transforms.Compose([
    transforms.Resize((SIZE, SIZE)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
])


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
                data = r.raw.read(MAX_BYTES + 1, decode_content=True)
                break
        else:
            raise UserError("image_url redirected too many times")
    except requests.RequestException as e:
        raise UserError(f"Could not download image_url ({e.__class__.__name__})")
    if len(data) > MAX_BYTES:
        raise UserError("Image is larger than 15 MB")
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception:
        raise UserError("image_url is not a readable image (use JPG, PNG or WEBP)")
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    return img


def handler(job):
    inp = job.get("input") or {}
    t0 = time.time()
    try:
        img = load_image(str(inp.get("image_url", "")))
    except UserError as e:
        return {"user_error": str(e)}
    t1 = time.time()

    x = to_tensor(img).unsqueeze(0).to(DEVICE)
    if DEVICE == "cuda":
        x = x.half()
    with torch.no_grad():
        pred = model(x)[-1].sigmoid().float().cpu()[0].squeeze()
    mask = transforms.ToPILImage()(pred).resize(img.size, Image.BILINEAR)
    t2 = time.time()

    out = img.copy()
    out.putalpha(mask)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    # RunPod caps job output size; keep the base64 payload well under it
    while buf.tell() > MAX_OUTPUT_BYTES and max(out.size) > 512:
        out.thumbnail((int(max(out.size) * 0.75),) * 2, Image.LANCZOS)
        buf = io.BytesIO()
        out.save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return {
        "image": {"url": f"data:image/png;base64,{b64}", "content_type": "image/png", "width": out.width, "height": out.height},
        "timings": {"download": round(t1 - t0, 3), "inference": round(t2 - t1, 3), "device": DEVICE},
    }


runpod.serverless.start({"handler": handler})
