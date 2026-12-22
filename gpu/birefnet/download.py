# Runs at image build time: bakes BiRefNet's weights and code into the image,
# so cold starts don't download anything.
import os
from transformers import AutoModelForImageSegmentation

AutoModelForImageSegmentation.from_pretrained(os.environ.get("MODEL_ID", "ZhengPeng7/BiRefNet"), trust_remote_code=True)
print("BiRefNet weights cached")
