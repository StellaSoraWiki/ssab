# SPDX-License-Identifier: CC0-1.0

"""Generate pinned wHash reference fixtures. Run with `uv run --group goldens`."""

import hashlib
import importlib.metadata
import json
from pathlib import Path

import imagehash
import numpy as np
import pywt
from PIL import Image, __version__ as pillow_version

ROOT = Path(__file__).parent / "testdata" / "whash"
SIZE = 8
UPSTREAM_FILE = "upstream-imagehash.png"
UPSTREAM_SHA256 = "35134f60585946fba3e705db56d4941241bb174207a92e2cd46498efa055a936"
UPSTREAM_HASH = "ffd391818181a5e7"
UPSTREAM_REVISION = "c1be9f4d3be1247e87269b307dcbc6cc0eee3a6f"


def pipeline(image: Image.Image) -> dict:
    resized = image.convert("L").resize((SIZE * 2, SIZE * 2), Image.Resampling.LANCZOS)
    pixels = np.asarray(resized, dtype=np.float64) / 255
    first = list(pywt.wavedec2(pixels, "haar", level=4))
    first[0] *= 0
    without_max_ll = pywt.waverec2(first, "haar")
    low = np.asarray(pywt.wavedec2(without_max_ll, "haar", level=1)[0])
    median = float(np.median(low))
    bits = low > median
    unstable = np.flatnonzero(np.abs(low.ravel() - median) <= 1e-12).tolist()
    staged_hash = str(imagehash.ImageHash(bits))
    api_hash = str(imagehash.whash(image, hash_size=SIZE, image_scale=SIZE * 2))
    if staged_hash != api_hash:
        raise ValueError(
            f"staged pipeline hash {staged_hash} differs from ImageHash API {api_hash}"
        )
    return {
        "resized_gray": list(resized.tobytes()),
        "coefficients_after_max_ll_removal": without_max_ll.ravel().tolist(),
        "low_coefficients": low.ravel().tolist(),
        "median": median,
        "near_median_indices": unstable,
        "unstable_bits": unstable,
        "hash_bits": bits.astype(np.uint8).ravel().tolist(),
        "hash_hex": staged_hash,
        "float_tolerance": 1e-10,
    }


def source_record(path: Path, width: int, height: int) -> dict:
    raw = path.read_bytes()
    return {
        "file": path.name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "width": width,
        "height": height,
    }


def fixture(path: Path, image: Image.Image) -> dict:
    return {"source": source_record(path, *image.size), "size": SIZE, **pipeline(image)}


def main() -> None:
    upstream_path = ROOT / UPSTREAM_FILE
    raw = upstream_path.read_bytes()
    checksum = hashlib.sha256(raw).hexdigest()
    upstream_image = Image.open(upstream_path)
    upstream_hash = str(imagehash.whash(upstream_image, hash_size=SIZE))
    if checksum != UPSTREAM_SHA256 or upstream_hash != UPSTREAM_HASH:
        raise ValueError(
            f"upstream wHash fixture mismatch: sha256={checksum}, hash={upstream_hash}"
        )

    ROOT.mkdir(parents=True, exist_ok=True)
    fixtures = {}
    cases = [
        ("small-odd", Image.new("L", (3, 2))),
        ("rgb-color", Image.new("RGB", (5, 3))),
        ("rgba-alpha", Image.new("RGBA", (4, 3))),
        ("resize-wide", Image.new("L", (19, 7))),
        ("resize-tall", Image.new("L", (7, 19))),
    ]
    cases[0][1].putdata([0, 80, 255, 255, 40, 0])
    cases[1][1].putdata([(v, v, v) for v in [0, 80, 255, 255, 40]] * 3)
    cases[2][1].putdata(
        [(v, v, v, a) for v, a in [(0, 255), (80, 128), (255, 0), (40, 255)]] * 3
    )
    for _, image in cases[3:]:
        image.putdata([73] * (image.width * image.height))
    for name, image in cases:
        path = ROOT / f"{name}.png"
        image.save(path, optimize=False)
        fixtures[name] = fixture(path, image)

    versions = {
        "imagehash": importlib.metadata.version("ImageHash"),
        "pywavelets_distribution": importlib.metadata.version("PyWavelets"),
        "pywavelets_module": pywt.__version__,
        "pillow": pillow_version,
        "numpy": np.__version__,
    }
    for name, value in fixtures.items():
        value["reference"] = versions
    output = {
        "upstream_check": {
            "repository": "https://github.com/JohannesBuchner/imagehash",
            "revision": UPSTREAM_REVISION,
            "file": "tests/data/imagehash.png",
            "sha256": UPSTREAM_SHA256,
            "published_hash": UPSTREAM_HASH,
        },
        "fixtures": fixtures,
    }
    (ROOT / "fixtures.json").write_text(json.dumps(output, indent=2) + "\n")


if __name__ == "__main__":
    main()
