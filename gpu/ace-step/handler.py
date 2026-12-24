"""RunPod Serverless handler: ACE-Step 1.5 XL Turbo text-to-music (MIT, ACE Studio & StepFun).

Weights are NOT in the image: the endpoint's "Model" field (RunPod cached models) is set to
ACE-Music/acestep-v15-xl-turbo-diffusers (ungated, no token needed), and RunPod mounts the cache at
/runpod-volume/huggingface-cache/hub.

Input:  {"prompt": str (style, genre, instruments, mood), "duration": 10-120 (seconds),
         "lyrics": str (optional; omitted = instrumental), "vocal_language": "en" | ...,
         "bpm": 40-200, "key": "C major" | ..., "seed": int, "output_format": "mp3" | "wav"}
Output: {"audio": {"url": "data:audio/mpeg;base64,...", "content_type", "duration", "sample_rate", "channels"},
         "seed": int, "timings": {...}}
Bad input returns {"user_error": "..."}.
"""
import base64
import io
import os
import random
import re
import subprocess
import time
import wave

import imageio_ffmpeg
import numpy as np
import runpod
import torch
from diffusers import AceStepPipeline

MODEL_ID = os.environ.get("ACESTEP_MODEL_ID", "ACE-Music/acestep-v15-xl-turbo-diffusers")
EXPECTED_REVISION = os.environ.get("ACESTEP_MODEL_REVISION", "")
CACHE_HUB = "/runpod-volume/huggingface-cache/hub"
MIN_SECONDS, MAX_SECONDS = 10, 120
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
KEY_RE = re.compile(r"^[A-G](#|b)? (major|minor)$")
LANGUAGES = {"en", "zh", "ja", "ko", "es", "fr", "de", "pt", "it", "ru"}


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
pipe = AceStepPipeline.from_pretrained(model_dir, torch_dtype=torch.bfloat16, local_files_only=True).to("cuda")
pipe.vae.enable_tiling()  # bounded decode memory for long tracks
SAMPLE_RATE = pipe.sample_rate
print(f"ACE-Step {model_rev[:7]} loaded in {time.time() - t_load:.1f}s ({SAMPLE_RATE} Hz)", flush=True)


def to_wav(pcm16: np.ndarray) -> bytes:
    """pcm16: (samples, channels) int16"""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(pcm16.shape[1])
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm16.tobytes())
    return buf.getvalue()


def to_mp3(wav: bytes) -> bytes:
    p = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "wav", "-i", "pipe:0", "-c:a", "libmp3lame", "-b:a", "192k", "-f", "mp3", "pipe:1"],
        input=wav, capture_output=True, timeout=120,
    )
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError(f"mp3 encode failed: {p.stderr.decode(errors='replace')[:300]}")
    return p.stdout


def handler(job):
    inp = job.get("input") or {}
    prompt = str(inp.get("prompt") or "").strip()
    if not prompt or len(prompt) > 512:
        return {"user_error": "prompt is required (up to 512 characters): describe the style, genre, instruments and mood"}
    try:
        duration = float(inp.get("duration", 30))
    except (TypeError, ValueError):
        return {"user_error": f"duration must be a number of seconds from {MIN_SECONDS} to {MAX_SECONDS}"}
    if not MIN_SECONDS <= duration <= MAX_SECONDS:
        return {"user_error": f"duration must be a number of seconds from {MIN_SECONDS} to {MAX_SECONDS}"}
    lyrics = str(inp.get("lyrics") or "").strip()
    if len(lyrics) > 3000:
        return {"user_error": "lyrics can be up to 3000 characters"}
    language = inp.get("vocal_language", "en")
    if language not in LANGUAGES:
        return {"user_error": "vocal_language must be one of " + ", ".join(sorted(LANGUAGES))}
    bpm = inp.get("bpm")
    if bpm is not None and (not isinstance(bpm, int) or not 40 <= bpm <= 200):
        return {"user_error": "bpm must be a whole number from 40 to 200"}
    key = inp.get("key")
    if key is not None and not (isinstance(key, str) and KEY_RE.match(key)):
        return {"user_error": 'key must look like "C major" or "F# minor"'}
    fmt = inp.get("output_format", "mp3")
    if fmt not in ("mp3", "wav"):
        return {"user_error": "output_format must be mp3 or wav"}
    seed = inp.get("seed")
    seed = random.randint(0, 2**31 - 1) if seed is None else int(seed)

    t0 = time.time()
    audio = pipe(
        prompt=prompt,
        lyrics=lyrics or "[Instrumental]",
        vocal_language=language,
        audio_duration=duration,
        bpm=bpm,
        keyscale=key,
        generator=torch.Generator(device="cuda").manual_seed(seed),
    ).audios[0]  # (channels, samples), float, peak-normalised to -1 dBFS
    t1 = time.time()

    pcm16 = (audio.float().clamp(-1, 1).T.cpu().numpy() * 32767).astype(np.int16)
    data = to_wav(pcm16)
    ctype = "audio/wav"
    if fmt == "mp3":
        data, ctype = to_mp3(data), "audio/mpeg"
    if len(data) > MAX_OUTPUT_BYTES:
        return {"user_error": "The WAV result is too large; use output_format mp3 or a shorter duration"}
    torch.cuda.empty_cache()
    return {
        "audio": {"url": f"data:{ctype};base64," + base64.b64encode(data).decode(), "content_type": ctype,
                  "duration": round(pcm16.shape[0] / SAMPLE_RATE, 2), "sample_rate": SAMPLE_RATE, "channels": pcm16.shape[1]},
        "seed": seed,
        "timings": {"generate": round(t1 - t0, 3), "encode": round(time.time() - t1, 3), "model_revision": model_rev},
    }


runpod.serverless.start({"handler": handler})
