"""RunPod Serverless handler: Whisper large-v3-turbo speech-to-text with word timings and captions (MIT, OpenAI).

Input:  {"audio_url": str (audio or video file, max 100 MB, max 10 minutes of audio),
         "language": "en" | "fr" | ... (optional; detected when omitted),
         "max_chars_per_caption": 16-84 (default 42)}
Output: {"text", "language", "duration",
         "words":    [{"word", "start", "end"}],
         "captions": [{"start", "end", "text"}],
         "srt": {"url": "data:application/x-subrip;base64,...", "content_type"},
         "vtt": {"url": "data:text/vtt;base64,...", "content_type"},
         "timings": {...}}
Bad input returns {"user_error": "..."}. Weights are baked into the image.
"""
import base64
import ipaddress
import os
import socket
import subprocess
import tempfile
import time
from urllib.parse import urljoin, urlparse

import imageio_ffmpeg
import numpy as np
import requests
import runpod
import torch
from huggingface_hub import snapshot_download
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor, pipeline

REPO = os.environ.get("WHISPER_MODEL_ID", "openai/whisper-large-v3-turbo")
REVISION = os.environ["WHISPER_MODEL_REVISION"]
SR = 16000
MAX_SECONDS = 600
MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024
# Word timings make the model return every attention map (all 32 encoder layers) for each 30 s chunk:
# ~3 GB per chunk in a batch. Batch 8 ran out of memory on a 20 GB GPU; 2 fits 16 GB cards.
BATCH_SIZE = 2

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
DTYPE = torch.float16 if DEVICE == "cuda" else torch.float32
t_load = time.time()
model_dir = snapshot_download(REPO, revision=REVISION, local_files_only=True)  # baked in at build time
# eager attention: word timings come from cross-attention weights, which SDPA kernels don't return
model = AutoModelForSpeechSeq2Seq.from_pretrained(model_dir, torch_dtype=DTYPE, low_cpu_mem_usage=True,
                                                  attn_implementation="eager").to(DEVICE).eval()
processor = AutoProcessor.from_pretrained(model_dir)
asr = pipeline("automatic-speech-recognition", model=model, tokenizer=processor.tokenizer,
               feature_extractor=processor.feature_extractor, torch_dtype=DTYPE, device=DEVICE)
LANGUAGES = {k.strip("<|>") for k in model.generation_config.lang_to_id}
print(f"Whisper {REVISION[:7]} loaded in {time.time() - t_load:.1f}s ({DEVICE}, {len(LANGUAGES)} languages)", flush=True)


class UserError(Exception):
    pass


def assert_public(url: str) -> None:
    """Refuse URLs that resolve to private/internal addresses (SSRF)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UserError("audio_url must be an http(s) URL")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror:
        raise UserError("audio_url host could not be resolved")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise UserError("audio_url must be publicly reachable")


def download(url: str, path: str) -> None:
    try:
        for _ in range(5):  # follow redirects by hand so every hop is checked
            assert_public(url)
            with requests.get(url, stream=True, timeout=30, allow_redirects=False) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                size = 0
                with open(path, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        size += len(chunk)
                        if size > MAX_DOWNLOAD_BYTES:
                            raise UserError("File is larger than 100 MB")
                        f.write(chunk)
                return
        raise UserError("audio_url redirected too many times")
    except requests.RequestException as e:
        raise UserError(f"Could not download audio_url ({e.__class__.__name__})")


def decode(path: str) -> np.ndarray:
    """Any audio/video file -> 16 kHz mono float32 (one second past the limit, to detect overlong input)."""
    p = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-i", path, "-t", str(MAX_SECONDS + 1),
         "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1"],
        capture_output=True, timeout=180,
    )
    audio = np.frombuffer(p.stdout, dtype=np.float32)
    if p.returncode != 0 or audio.size == 0:
        raise UserError("audio_url has no readable audio track (use MP3, WAV, M4A, OGG, MP4, MOV or WEBM)")
    if audio.size > MAX_SECONDS * SR:
        raise UserError(f"Audio is longer than {MAX_SECONDS // 60} minutes")
    return audio.copy()


@torch.inference_mode()
def detect_language(audio: np.ndarray) -> str:
    feats = processor.feature_extractor(audio[: 30 * SR], sampling_rate=SR, return_tensors="pt").input_features
    lang_ids = model.detect_language(feats.to(DEVICE, DTYPE))
    return processor.tokenizer.decode(lang_ids[0]).strip("<|> ")


def clean_words(chunks, duration: float):
    """Pipeline word chunks -> [{"word", "start", "end"}] with no missing or backwards times."""
    words, prev_end = [], 0.0
    for i, c in enumerate(chunks):
        text = c.get("text") or ""
        if not text.strip():
            continue
        start, end = c.get("timestamp") or (None, None)
        start = prev_end if start is None else max(float(start), 0.0)
        if end is None:
            nxt = next((n["timestamp"][0] for n in chunks[i + 1:] if n.get("timestamp") and n["timestamp"][0] is not None), None)
            end = nxt if nxt is not None else min(start + 0.5, duration)
        end = max(float(end), start)
        words.append({"word": text, "start": round(start, 2), "end": round(end, 2)})
        prev_end = end
    return words


def build_captions(words, max_chars: int, max_dur=6.0, max_gap=0.8):
    caps, cur = [], []

    def flush():
        if cur:
            caps.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": "".join(w["word"] for w in cur).strip()})
            cur.clear()

    for w in words:
        if cur:
            too_long = len(("".join(x["word"] for x in cur) + w["word"]).strip()) > max_chars
            if too_long or w["start"] - cur[-1]["end"] > max_gap or w["end"] - cur[0]["start"] > max_dur:
                flush()
        cur.append(w)
        if w["word"].rstrip().endswith((".", "?", "!", "。", "？", "！")):
            flush()
    flush()
    return caps


def ts(t: float, sep: str) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def to_srt(caps) -> str:
    return "\n".join(f"{i}\n{ts(c['start'], ',')} --> {ts(c['end'], ',')}\n{c['text']}\n" for i, c in enumerate(caps, 1))


def to_vtt(caps) -> str:
    return "WEBVTT\n\n" + "\n".join(f"{ts(c['start'], '.')} --> {ts(c['end'], '.')}\n{c['text']}\n" for c in caps)


def data_file(text: str, ctype: str):
    return {"url": f"data:{ctype};base64," + base64.b64encode(text.encode("utf-8")).decode(), "content_type": ctype}


def handler(job):
    inp = job.get("input") or {}
    language = inp.get("language")
    if language is not None and language not in LANGUAGES:
        return {"user_error": "language must be a Whisper language code such as en, es, fr, de, pt, ja, zh (or omit it)"}
    try:
        max_chars = int(inp.get("max_chars_per_caption", 42))
    except (TypeError, ValueError):
        return {"user_error": "max_chars_per_caption must be a number from 16 to 84"}
    if not 16 <= max_chars <= 84:
        return {"user_error": "max_chars_per_caption must be a number from 16 to 84"}

    t0 = time.time()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "input")
            download(str(inp.get("audio_url", "")), path)
            audio = decode(path)
    except UserError as e:
        return {"user_error": str(e)}
    except subprocess.TimeoutExpired:
        return {"user_error": "audio_url took too long to decode"}
    duration = round(audio.size / SR, 2)
    t1 = time.time()

    if not language:
        language = detect_language(audio)
    t2 = time.time()
    try:
        out = asr({"raw": audio, "sampling_rate": SR}, chunk_length_s=30, batch_size=BATCH_SIZE, return_timestamps="word",
                  generate_kwargs={"language": language, "task": "transcribe"})
    finally:
        if DEVICE == "cuda":
            torch.cuda.empty_cache()  # give the attention maps back before the next job
    t3 = time.time()

    words = clean_words(out.get("chunks") or [], duration)
    caps = build_captions(words, max_chars)
    return {
        "text": (out.get("text") or "").strip(),
        "language": language,
        "duration": duration,
        "words": words,
        "captions": caps,
        "srt": data_file(to_srt(caps), "application/x-subrip"),
        "vtt": data_file(to_vtt(caps), "text/vtt"),
        "timings": {"download_decode": round(t1 - t0, 3), "detect": round(t2 - t1, 3), "transcribe": round(t3 - t2, 3),
                    "audio_seconds": duration, "device": DEVICE},
    }


runpod.serverless.start({"handler": handler})
