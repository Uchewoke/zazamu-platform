"""RunPod Serverless handler: Real-ESRGAN x4plus image upscaling (BSD-3, xinntao), loaded with spandrel.

Input:  {"image_url": str, "scale": 2 | 4, "output_format": "jpeg" | "png"}
Output: {"image": {"url": "data:image/...;base64,...", "content_type", "width", "height"}, "timings": {...}}
        Transparency is kept (alpha is resized separately) when output_format is png.
Limits: output is at most 4096 px on its longest side (the input is downscaled first if needed).
Bad input returns {"user_error": "..."}.
"""
import base64
import io
import ipaddress
import os
import socket
import time
from urllib.parse import urljoin, urlparse

import numpy as np
import requests
import runpod
import torch
from PIL import Image, ImageOps
from spandrel import ModelLoader

WEIGHTS = os.environ.get("ESRGAN_WEIGHTS", "/models/esrgan/RealESRGAN_x4plus.pth")
MAX_OUTPUT_SIDE = 4096
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
TILE, PAD = 512, 16  # tiled inference keeps GPU memory flat for large inputs

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
t_load = time.time()
model = ModelLoader().load_from_file(WEIGHTS).to(DEVICE).eval()
HALF = DEVICE == "cuda" and model.supports_half
if HALF:
    model.half()
NATIVE = model.scale  # 4
print(f"Real-ESRGAN x{NATIVE} loaded in {time.time() - t_load:.1f}s ({DEVICE}, half={HALF})", flush=True)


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
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        img.load()
    except Exception:
        raise UserError("image_url is not a readable image (use JPG, PNG or WEBP)")
    return img


@torch.inference_mode()
def upscale_rgb(img: Image.Image) -> Image.Image:
    """Run the x4 model over the image in overlapping tiles."""
    x = torch.from_numpy(np.asarray(img, dtype=np.float32) / 255.0).permute(2, 0, 1).unsqueeze(0).to(DEVICE)
    if HALF:
        x = x.half()
    _, _, h, w = x.shape
    out = torch.zeros((1, 3, h * NATIVE, w * NATIVE), dtype=x.dtype, device=DEVICE)
    for y0 in range(0, h, TILE):
        for x0 in range(0, w, TILE):
            y1, x1 = min(y0 + TILE, h), min(x0 + TILE, w)
            py0, px0, py1, px1 = max(y0 - PAD, 0), max(x0 - PAD, 0), min(y1 + PAD, h), min(x1 + PAD, w)
            tile = model(x[:, :, py0:py1, px0:px1])
            oy, ox = (y0 - py0) * NATIVE, (x0 - px0) * NATIVE
            out[:, :, y0 * NATIVE:y1 * NATIVE, x0 * NATIVE:x1 * NATIVE] = tile[:, :, oy:oy + (y1 - y0) * NATIVE, ox:ox + (x1 - x0) * NATIVE]
    arr = (out.squeeze(0).float().clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255.0).round().astype(np.uint8)
    return Image.fromarray(arr)


def encode(img: Image.Image, fmt: str):
    if fmt == "png":
        buf = io.BytesIO()
        img.save(buf, "PNG", compress_level=3)  # optimize=True took ~10 s on a 7 MP image for little gain
        if buf.tell() > MAX_OUTPUT_BYTES:
            raise UserError("The PNG result is too large; use output_format jpeg or a smaller scale")
        return buf.getvalue(), "image/png"
    rgb = img.convert("RGB")
    for q in (95, 90, 85, 80):
        buf = io.BytesIO()
        rgb.save(buf, "JPEG", quality=q, subsampling=0 if q >= 90 else 2)
        if buf.tell() <= MAX_OUTPUT_BYTES:
            break
    return buf.getvalue(), "image/jpeg"


def handler(job):
    inp = job.get("input") or {}
    try:
        scale = int(inp.get("scale", 4))
    except (TypeError, ValueError):
        return {"user_error": "scale must be 2 or 4"}
    if scale not in (2, 4):
        return {"user_error": "scale must be 2 or 4"}
    fmt = inp.get("output_format", "jpeg")
    if fmt not in ("jpeg", "png"):
        return {"user_error": "output_format must be jpeg or png"}
    t0 = time.time()
    try:
        img = load_image(str(inp.get("image_url", "")))
        alpha = img.getchannel("A") if fmt == "png" and "A" in img.getbands() else None
        rgb = img.convert("RGB")
        # Keep the final image within MAX_OUTPUT_SIDE: shrink the input first if needed
        max_in = MAX_OUTPUT_SIDE // scale
        if max(rgb.size) > max_in:
            ratio = max_in / max(rgb.size)
            size = (max(1, round(rgb.width * ratio)), max(1, round(rgb.height * ratio)))
            rgb = rgb.resize(size, Image.LANCZOS)
            alpha = alpha.resize(size, Image.LANCZOS) if alpha else None
        t1 = time.time()
        up = upscale_rgb(rgb)
        if scale != NATIVE:
            up = up.resize((rgb.width * scale, rgb.height * scale), Image.LANCZOS)
        if alpha is not None:
            up.putalpha(alpha.resize(up.size, Image.LANCZOS))
        t2 = time.time()
        data, ctype = encode(up, fmt)
    except UserError as e:
        return {"user_error": str(e)}
    return {
        "image": {"url": f"data:{ctype};base64," + base64.b64encode(data).decode(), "content_type": ctype,
                  "width": up.width, "height": up.height},
        "timings": {"download": round(t1 - t0, 3), "inference": round(t2 - t1, 3), "encode": round(time.time() - t2, 3),
                    "input": f"{rgb.width}x{rgb.height}", "scale": scale, "device": DEVICE},
    }


runpod.serverless.start({"handler": handler})
