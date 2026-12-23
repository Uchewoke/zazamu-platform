# RunPod Serverless GPU worker: BiRefNet background removal (MIT license, ZhengPeng7/BiRefNet).
# Lives at the repo root so RunPod's GitHub builder uses its defaults (Dockerfile path "Dockerfile", context = repo root).
FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime

WORKDIR /app
COPY gpu/birefnet/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Bake the model into the image (fast, offline cold starts)
ENV HF_HOME=/models
ENV MODEL_ID=ZhengPeng7/BiRefNet
COPY gpu/birefnet/download.py ./
RUN python download.py
ENV HF_HUB_OFFLINE=1
ENV TRANSFORMERS_OFFLINE=1

COPY gpu/birefnet/handler.py ./
CMD ["python", "-u", "handler.py"]
