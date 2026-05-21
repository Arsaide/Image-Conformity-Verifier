"""Image verification logic: hashing, comparison, verdict generation."""
import hashlib
from dataclasses import dataclass
from pathlib import Path

import imagehash
from PIL import Image

# Hash size used by imagehash (default 8 → 64-bit hash, max Hamming distance = 64)
HASH_SIZE = 8
MAX_HAMMING = HASH_SIZE * HASH_SIZE  # 64

# Verdict thresholds (in terms of similarity score 0..1)
VERDICT_MATCH = 0.95
VERDICT_LIKELY = 0.85
VERDICT_POSSIBLE = 0.70

# Default similarity threshold for "verified" verdict
DEFAULT_THRESHOLD = 0.85


@dataclass
class ImageFingerprint:
    """Computed fingerprint of an image."""
    phash: str
    dhash: str
    ahash: str
    sha256: str
    width: int
    height: int
    size_bytes: int


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 of file contents."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_fingerprint(path: Path) -> ImageFingerprint:
    """Compute full fingerprint of an image file."""
    sha = compute_file_sha256(path)
    size = path.stat().st_size

    with Image.open(path) as img:
        img.load()
        width, height = img.size
        phash = str(imagehash.phash(img, hash_size=HASH_SIZE))
        dhash = str(imagehash.dhash(img, hash_size=HASH_SIZE))
        ahash = str(imagehash.average_hash(img, hash_size=HASH_SIZE))

    return ImageFingerprint(
        phash=phash,
        dhash=dhash,
        ahash=ahash,
        sha256=sha,
        width=width,
        height=height,
        size_bytes=size,
    )


def hamming_distance(hash_a: str, hash_b: str) -> int:
    """Hamming distance between two hex-encoded perceptual hashes."""
    h1 = imagehash.hex_to_hash(hash_a)
    h2 = imagehash.hex_to_hash(hash_b)
    return h1 - h2  # imagehash overloads subtraction as Hamming distance


def similarity_from_distance(distance: int) -> float:
    """Map Hamming distance (0..MAX) to similarity score (1.0..0.0)."""
    if distance < 0:
        distance = 0
    if distance > MAX_HAMMING:
        distance = MAX_HAMMING
    return round(1.0 - distance / MAX_HAMMING, 4)


def histogram_similarity(path_a: Path, path_b: Path) -> float:
    """Histogram-based similarity (color-sensitive), 0..1."""
    with Image.open(path_a) as img_a, Image.open(path_b) as img_b:
        a = img_a.convert("RGB").resize((128, 128))
        b = img_b.convert("RGB").resize((128, 128))
        hist_a = a.histogram()
        hist_b = b.histogram()

    total = sum(hist_a) + sum(hist_b)
    if total == 0:
        return 0.0
    diff = sum(abs(x - y) for x, y in zip(hist_a, hist_b))
    return round(1.0 - diff / total, 4)


def verdict_for(similarity: float, threshold: float = DEFAULT_THRESHOLD) -> str:
    """Human-readable verdict label."""
    if similarity >= VERDICT_MATCH:
        return "MATCH"
    if similarity >= threshold:
        return "LIKELY_MATCH"
    if similarity >= VERDICT_POSSIBLE:
        return "POSSIBLE_MATCH"
    return "NO_MATCH"
