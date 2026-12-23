"""RunPod Serverless handler: Kokoro-82M text-to-speech (Apache 2.0, hexgrad).

English voices (American "a*", British "b*"). 24 kHz mono. Weights and voices are baked into the image.

Input:  {"text": str (max 5000 chars), "voice": "af_heart" | ..., "speed": 0.5-2.0, "output_format": "mp3" | "wav"}
Output: {"audio": {"url": "data:audio/mpeg;base64,...", "content_type", "duration", "sample_rate"}, "timings": {...}}
Bad input returns {"user_error": "..."}.
"""
import base64
import io
import os
import subprocess
import time
import wave

import imageio_ffmpeg
import numpy as np
import runpod
import torch
from huggingface_hub import snapshot_download
from kokoro import KModel, KPipeline

REPO = os.environ.get("KOKORO_MODEL_ID", "hexgrad/Kokoro-82M")
REVISION = os.environ["KOKORO_MODEL_REVISION"]
SAMPLE_RATE = 24000
MAX_CHARS = 5000
MAX_OUTPUT_BYTES = 8 * 1024 * 1024

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
t_load = time.time()
model_dir = snapshot_download(REPO, revision=REVISION, local_files_only=True)  # baked in at build time
model = KModel(repo_id=REPO, config=os.path.join(model_dir, "config.json"),
               model=os.path.join(model_dir, "kokoro-v1_0.pth")).to(DEVICE).eval()
VOICES = sorted(f[:-3] for f in os.listdir(os.path.join(model_dir, "voices")) if f[:2] in ("af", "am", "bf", "bm") and f.endswith(".pt"))
pipelines = {lang: KPipeline(lang_code=lang, repo_id=REPO, model=model) for lang in ("a", "b")}
voice_packs = {v: pipelines[v[0]].load_voice(os.path.join(model_dir, "voices", f"{v}.pt")) for v in VOICES}
print(f"Kokoro {REVISION[:7]} loaded in {time.time() - t_load:.1f}s ({len(VOICES)} voices, {DEVICE})", flush=True)


def to_wav(pcm16: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm16.tobytes())
    return buf.getvalue()


def to_mp3(wav: bytes) -> bytes:
    p = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "wav", "-i", "pipe:0", "-c:a", "libmp3lame", "-b:a", "128k", "-f", "mp3", "pipe:1"],
        input=wav, capture_output=True, timeout=120,
    )
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError(f"mp3 encode failed: {p.stderr.decode(errors='replace')[:300]}")
    return p.stdout


def handler(job):
    inp = job.get("input") or {}
    text = inp.get("text")
    if not isinstance(text, str) or not text.strip():
        return {"user_error": "text is required"}
    if len(text) > MAX_CHARS:
        return {"user_error": f"text must be at most {MAX_CHARS} characters"}
    voice = inp.get("voice", "af_heart")
    if voice not in voice_packs:
        return {"user_error": f"voice must be one of {', '.join(VOICES)}"}
    try:
        speed = float(inp.get("speed", 1.0))
    except (TypeError, ValueError):
        return {"user_error": "speed must be a number"}
    if not 0.5 <= speed <= 2.0:
        return {"user_error": "speed must be between 0.5 and 2.0"}
    fmt = inp.get("output_format", "mp3")
    if fmt not in ("mp3", "wav"):
        return {"user_error": "output_format must be mp3 or wav"}

    t0 = time.time()
    chunks = []
    with torch.inference_mode():
        for result in pipelines[voice[0]](text, voice=voice_packs[voice], speed=speed, split_pattern=r"\n+"):
            if result.audio is not None:
                chunks.append(result.audio.detach().cpu().numpy())
    if not chunks:
        return {"user_error": "text produced no speech"}
    audio = np.concatenate(chunks)
    pcm16 = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    t1 = time.time()

    data, ctype = to_wav(pcm16), "audio/wav"
    if fmt == "mp3":
        data, ctype = to_mp3(data), "audio/mpeg"
    if len(data) > MAX_OUTPUT_BYTES:
        return {"user_error": "Audio is too long for one request; split the text or use mp3"}
    duration = round(len(pcm16) / SAMPLE_RATE, 2)
    return {
        "audio": {"url": f"data:{ctype};base64," + base64.b64encode(data).decode(), "content_type": ctype,
                  "duration": duration, "sample_rate": SAMPLE_RATE},
        "timings": {"inference": round(t1 - t0, 3), "encode": round(time.time() - t1, 3), "chars": len(text),
                    "audio_seconds": duration, "device": DEVICE},
    }


runpod.serverless.start({"handler": handler})
