# RunPod Serverless worker: BiRefNet background removal (MIT license, ZhengPeng7/BiRefNet)
# Works with either build context: the repo root or this folder (RunPod's builder doesn't document which it uses).
FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime

COPY . /src
RUN set -e; \
    if [ -f /src/handler.py ]; then SRC=/src; else SRC=/src/gpu/birefnet; fi; \
    mkdir -p /app; \
    cp "$SRC/handler.py" "$SRC/download.py" "$SRC/requirements.txt" /app/; \
    rm -rf /src
WORKDIR /app
RUN pip install --no-cache-dir -r requirements.txt

# Bake the model into the image (fast, offline cold starts)
ENV HF_HOME=/models MODEL_ID=ZhengPeng7/BiRefNet
RUN python download.py
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

CMD ["python", "-u", "handler.py"]
