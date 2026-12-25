"""RunPod Serverless handler: Qwen3-4B-Instruct-2507 text generation (Apache 2.0, Alibaba Qwen).

For ad copy, scripts, headlines and product descriptions. Non-thinking instruct model: answers directly.
Weights are NOT in the image: the endpoint's "Model" field (RunPod cached models) is set to
Qwen/Qwen3-4B-Instruct-2507 (ungated), and RunPod mounts the cache at /runpod-volume/huggingface-cache/hub.

Input:  {"prompt": str, "system": str (optional)}  or  {"messages": [{"role": "system"|"user"|"assistant", "content": str}]}
        plus "max_tokens" 1-2048 (default 512), "temperature" 0-2 (default 0.7), "top_p" 0.05-1 (default 0.8), "seed": int
Output: {"text": str, "finish_reason": "stop" | "length", "usage": {"prompt_tokens", "completion_tokens"}, "timings": {...}}
Bad input returns {"user_error": "..."}. The platform bills (input characters / 4 + max_tokens) per 1,000 tokens.
"""
import os
import random
import time

import runpod
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL_ID = os.environ.get("QWEN_MODEL_ID", "Qwen/Qwen3-4B-Instruct-2507")
EXPECTED_REVISION = os.environ.get("QWEN_MODEL_REVISION", "")
CACHE_HUB = "/runpod-volume/huggingface-cache/hub"
MAX_INPUT_CHARS = 24000   # must match the platform's input limits
MAX_INPUT_TOKENS = 8192
MAX_NEW_TOKENS = 2048
ROLES = {"system", "user", "assistant"}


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
tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
model = AutoModelForCausalLM.from_pretrained(model_dir, torch_dtype=torch.bfloat16, local_files_only=True).to("cuda").eval()
EOS_IDS = set(model.generation_config.eos_token_id if isinstance(model.generation_config.eos_token_id, list) else [model.generation_config.eos_token_id])
print(f"Qwen {model_rev[:7]} loaded in {time.time() - t_load:.1f}s", flush=True)


class UserError(Exception):
    pass


def build_messages(inp):
    if "messages" in inp and ("prompt" in inp or "system" in inp):
        raise UserError("Send either prompt (with optional system) or messages, not both")
    if "messages" in inp:
        msgs = inp["messages"]
        if not isinstance(msgs, list) or not 1 <= len(msgs) <= 50:
            raise UserError("messages must be a list of 1 to 50 {role, content} objects")
        out = []
        for m in msgs:
            if not isinstance(m, dict) or m.get("role") not in ROLES or not isinstance(m.get("content"), str):
                raise UserError('each message needs a role ("system", "user" or "assistant") and a text content')
            out.append({"role": m["role"], "content": m["content"]})
        if out[-1]["role"] != "user":
            raise UserError("the last message must be from the user")
        return out
    prompt = inp.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise UserError("prompt is required (or send messages)")
    out = []
    system = inp.get("system")
    if system is not None:
        if not isinstance(system, str):
            raise UserError("system must be text")
        out.append({"role": "system", "content": system})
    out.append({"role": "user", "content": prompt})
    return out


def number(inp, key, default, lo, hi, kind=float):
    v = inp.get(key, default)
    try:
        v = kind(v)
    except (TypeError, ValueError):
        raise UserError(f"{key} must be a number from {lo} to {hi}")
    if not lo <= v <= hi:
        raise UserError(f"{key} must be a number from {lo} to {hi}")
    return v


@torch.inference_mode()
def handler(job):
    inp = job.get("input") or {}
    try:
        messages = build_messages(inp)
        if sum(len(m["content"]) for m in messages) > MAX_INPUT_CHARS:
            raise UserError(f"Input is longer than {MAX_INPUT_CHARS} characters")
        max_tokens = number(inp, "max_tokens", 512, 1, MAX_NEW_TOKENS, int)
        temperature = number(inp, "temperature", 0.7, 0, 2)
        top_p = number(inp, "top_p", 0.8, 0.05, 1)
        seed = inp.get("seed")
        seed = random.randint(0, 2**31 - 1) if seed is None else int(seed)
        ids = tokenizer.apply_chat_template(messages, add_generation_prompt=True, return_tensors="pt").to("cuda")
        if ids.shape[1] > MAX_INPUT_TOKENS:
            raise UserError(f"Input is longer than {MAX_INPUT_TOKENS} tokens")
    except UserError as e:
        return {"user_error": str(e)}

    torch.manual_seed(seed)
    t0 = time.time()
    sample = temperature > 0
    out = model.generate(
        ids, attention_mask=torch.ones_like(ids), max_new_tokens=max_tokens, do_sample=sample,
        temperature=temperature if sample else None, top_p=top_p if sample else None, top_k=20 if sample else None,
        pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id,
    )
    new = out[0, ids.shape[1]:].tolist()
    t1 = time.time()
    stopped = bool(new) and new[-1] in EOS_IDS
    text = tokenizer.decode(new, skip_special_tokens=True).strip()
    return {
        "text": text,
        "finish_reason": "stop" if stopped else "length",
        "seed": seed,
        "usage": {"prompt_tokens": ids.shape[1], "completion_tokens": len(new)},
        "timings": {"generate": round(t1 - t0, 3), "tokens_per_second": round(len(new) / max(t1 - t0, 1e-6), 1), "model_revision": model_rev},
    }


runpod.serverless.start({"handler": handler})
