# RunPod Serverless GPU workers (one image for all of them; each endpoint picks one with the WORKER env var):
#   WORKER=birefnet      BiRefNet background removal (default)      weights baked in
#   WORKER=flux-schnell  FLUX.1 [schnell] text-to-image             weights from RunPod's model cache (endpoint "Model" field)
#   WORKER=wan-2.2-5b    Wan 2.2 TI2V-5B text/image-to-video        weights from RunPod's model cache (endpoint "Model" field)
#   WORKER=kokoro        Kokoro-82M text-to-speech (English)        weights baked in
#   WORKER=esrgan        Real-ESRGAN x4plus image upscaling (2x/4x)  weights baked in
#   WORKER=whisper       Whisper large-v3-turbo speech-to-text       weights baked in
#   WORKER=ace-step      ACE-Step 1.5 XL Turbo text-to-music         weights from RunPod's model cache (endpoint "Model" field)
#   WORKER=qwen-text     Qwen3-4B-Instruct-2507 text (ad copy)       weights from RunPod's model cache (endpoint "Model" field)
#   WORKER=qwen-image-edit  Qwen-Image-Edit-2511 + 4-step Lightning   base from RunPod's model cache, LoRA baked in (80 GB GPU)
# Lives at the repo root so RunPod's GitHub builder uses its defaults (Dockerfile path "Dockerfile", context = repo root).
FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime

# espeak-ng: pronunciation fallback for Kokoro's text-to-phoneme step
RUN apt-get update && apt-get install -y --no-install-recommends espeak-ng && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY gpu/birefnet/requirements.txt birefnet/requirements.txt
COPY gpu/flux-schnell/requirements.txt flux-schnell/requirements.txt
COPY gpu/wan-2.2-5b/requirements.txt wan-2.2-5b/requirements.txt
COPY gpu/kokoro/requirements.txt kokoro/requirements.txt
COPY gpu/esrgan/requirements.txt esrgan/requirements.txt
COPY gpu/whisper/requirements.txt whisper/requirements.txt
COPY gpu/ace-step/requirements.txt ace-step/requirements.txt
COPY gpu/qwen-text/requirements.txt qwen-text/requirements.txt
COPY gpu/qwen-image-edit/requirements.txt qwen-image-edit/requirements.txt
COPY gpu/constraints.txt constraints.txt
RUN pip install --no-cache-dir -c constraints.txt -r birefnet/requirements.txt -r flux-schnell/requirements.txt -r wan-2.2-5b/requirements.txt -r kokoro/requirements.txt -r esrgan/requirements.txt -r whisper/requirements.txt -r ace-step/requirements.txt -r qwen-text/requirements.txt -r qwen-image-edit/requirements.txt
# kokoro -> misaki[en] pulls in spaCy's transformer plugin, which spaCy imports on every load and which
# calls torch.jit.script (gone in torch 2.16). Kokoro uses the small non-transformer model, so remove it.
RUN pip uninstall -y spacy-curated-transformers curated-transformers curated-tokenizers \
 && python -c "from kokoro import KPipeline; [KPipeline(lang_code=l, model=False) for l in 'ab']; print('Kokoro text pipelines load')"

# Models baked into the image, pinned to reviewed Hugging Face commits. Update deliberately.
ENV HF_HOME=/models
# BiRefNet ships its own Python code (trust_remote_code), so the pin matters.
ENV MODEL_ID=ZhengPeng7/BiRefNet
ENV MODEL_REVISION=ee8863f3d5a45cee9a24359528309b5b8b8ced06
ENV SAFETY_MODEL_ID=Falconsai/nsfw_image_detection
ENV SAFETY_MODEL_REVISION=96cb0d0342c7afb80cab76ecc58b265fa44da256
# FLUX: expected revision of the cached model (a mismatch is logged, not fatal)
ENV FLUX_MODEL_ID=black-forest-labs/FLUX.1-schnell
ENV FLUX_MODEL_REVISION=169573f54945f633efbe126a40a5676b4228363c
ENV WAN_MODEL_ID=Wan-AI/Wan2.2-TI2V-5B-Diffusers
ENV WAN_MODEL_REVISION=b8fff7315c768468a5333511427288870b2e9635
ENV KOKORO_MODEL_ID=hexgrad/Kokoro-82M
ENV KOKORO_MODEL_REVISION=f3ff3571791e39611d31c381e3a41a3af07b4987
# Real-ESRGAN weights come from the GitHub release; the build fails unless the SHA-256 matches.
ENV ESRGAN_URL=https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth
ENV ESRGAN_SHA256=4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1
ENV ESRGAN_WEIGHTS=/models/esrgan/RealESRGAN_x4plus.pth
ENV WHISPER_MODEL_ID=openai/whisper-large-v3-turbo
ENV WHISPER_MODEL_REVISION=41f01f3fe87f28c78e2fbf8b568835947dd65ed9
# ACE-Step: expected revision of the cached model (a mismatch is logged, not fatal)
ENV ACESTEP_MODEL_ID=ACE-Music/acestep-v15-xl-turbo-diffusers
ENV ACESTEP_MODEL_REVISION=200ba991ae448051e14b0183157e35c2d27c9fb0
ENV QWEN_MODEL_ID=Qwen/Qwen3-4B-Instruct-2507
ENV QWEN_MODEL_REVISION=cdbee75f17c01a7cc42f958dc650907174af0554
# Qwen-Image-Edit: base from the model cache (expected revision; a mismatch is logged), Lightning LoRA baked in
ENV QWEN_EDIT_MODEL_ID=Qwen/Qwen-Image-Edit-2511
ENV QWEN_EDIT_MODEL_REVISION=6f3ccc0b56e431dc6a0c2b2039706d7d26f22cb9
ENV QWEN_EDIT_LORA_REPO=lightx2v/Qwen-Image-Edit-2511-Lightning
ENV QWEN_EDIT_LORA_FILE=Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors
ENV QWEN_EDIT_LORA_REVISION=107d238d68b8387e32843d0b4a2e24ceb0d3ad86
ENV QWEN_EDIT_LORA_PATH=/models/qwen-image-edit/lightning-4steps-bf16.safetensors

COPY gpu/birefnet/download.py birefnet/download.py
RUN python birefnet/download.py
COPY gpu/flux-schnell/download.py flux-schnell/download.py
RUN python flux-schnell/download.py
COPY gpu/kokoro/download.py kokoro/download.py
RUN python kokoro/download.py
COPY gpu/esrgan/download.py esrgan/download.py
RUN python esrgan/download.py
COPY gpu/whisper/download.py whisper/download.py
RUN python whisper/download.py
# ACE-Step weights come from the model cache; just make sure the installed diffusers has its pipeline
RUN python -c "from diffusers import AceStepPipeline; import diffusers; print('diffusers', diffusers.__version__, 'has AceStepPipeline')"
COPY gpu/qwen-image-edit/download.py qwen-image-edit/download.py
RUN python qwen-image-edit/download.py \
 && python -c "import inspect; from diffusers import QwenImageEditPlusPipeline, QwenImageTransformer2DModel; import peft; assert 'zero_cond_t' in inspect.signature(QwenImageTransformer2DModel.__init__).parameters; print('Qwen-Image-Edit 2511 supported; peft', peft.__version__)"
ENV HF_HUB_OFFLINE=1
ENV TRANSFORMERS_OFFLINE=1

COPY gpu/birefnet/handler.py birefnet/handler.py
COPY gpu/flux-schnell/handler.py flux-schnell/handler.py
COPY gpu/wan-2.2-5b/handler.py wan-2.2-5b/handler.py
COPY gpu/kokoro/handler.py kokoro/handler.py
COPY gpu/esrgan/handler.py esrgan/handler.py
COPY gpu/whisper/handler.py whisper/handler.py
COPY gpu/ace-step/handler.py ace-step/handler.py
COPY gpu/qwen-text/handler.py qwen-text/handler.py
COPY gpu/qwen-image-edit/handler.py qwen-image-edit/handler.py
ENV WORKER=birefnet
CMD ["sh", "-c", "exec python -u /app/$WORKER/handler.py"]
