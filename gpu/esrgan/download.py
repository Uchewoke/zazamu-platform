# Runs at image build time: downloads Real-ESRGAN x4plus weights, refuses them unless the SHA-256 matches,
# then loads them once with spandrel so a broken model or loader fails the build, not the endpoint.
import hashlib
import os
import urllib.request

URL = os.environ["ESRGAN_URL"]
SHA256 = os.environ["ESRGAN_SHA256"]
DEST = os.environ.get("ESRGAN_WEIGHTS", "/models/esrgan/RealESRGAN_x4plus.pth")

os.makedirs(os.path.dirname(DEST), exist_ok=True)
urllib.request.urlretrieve(URL, DEST)
digest = hashlib.sha256(open(DEST, "rb").read()).hexdigest()
if digest != SHA256:
    os.remove(DEST)
    raise SystemExit(f"Real-ESRGAN weights hash mismatch: got {digest}, expected {SHA256}")

from spandrel import ModelLoader  # noqa: E402

m = ModelLoader().load_from_file(DEST)
print(f"Real-ESRGAN weights verified and loadable (x{m.scale}, {m.architecture.name})")
