# Runs at image build time: bakes BiRefNet's weights and code into the image,
# so cold starts don't download anything.
import os
from transformers import AutoModelForImageSegmentation

# trust_remote_code runs the model repo's own Python, so pin it to a reviewed commit (MODEL_REVISION).
AutoModelForImageSegmentation.from_pretrained(
    os.environ.get("MODEL_ID", "ZhengPeng7/BiRefNet"),
    revision=os.environ["MODEL_REVISION"],
    trust_remote_code=True,
)
print("BiRefNet weights cached")
