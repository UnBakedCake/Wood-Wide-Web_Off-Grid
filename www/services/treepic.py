"""Hide a whole backup inside a picture of your tree (steganography), so the tree picture is the save file.

The backup's bytes go into the lowest 2 bits of every red, green and blue value, which changes each
colour by at most 3/255: invisible to the eye. A 1600-pixel-wide picture holds about 1.4 MB, and the
picture is drawn bigger when there's more to hide. A short header (magic, length, SHA-256) means a
picture that was resized, cropped or converted to JPEG is recognised as damaged rather than
restored wrongly. Only lossless PNG keeps the hidden data intact.

Pure standard library: bytes.translate and slicing do the bit work in C, so even megabytes are fast."""
from __future__ import annotations

import hashlib
import struct

from PIL import Image

MAGIC = b"WWWB"
VERSION = 1
HEADER = struct.Struct(">4sBI32s")  # magic, version, payload length, sha256 of payload
BITS = 2  # low bits used per colour value
PER_BYTE = 8 // BITS  # colour values needed per hidden byte

_CLEAR = bytes(b & ~((1 << BITS) - 1) & 0xFF for b in range(256))
_LOW = bytes(b & ((1 << BITS) - 1) for b in range(256))
# _SPLIT[k] maps a byte to its k-th 2-bit piece (most significant first)
_SPLIT = [bytes((b >> (8 - BITS * (k + 1))) & ((1 << BITS) - 1) for b in range(256)) for k in range(PER_BYTE)]
_SHIFT = [bytes((b << (8 - BITS * (k + 1))) & 0xFF if b < (1 << BITS) else 0 for b in range(256))
          for k in range(PER_BYTE)]


class DamagedPicture(ValueError):
    """The picture has a hidden backup, but it no longer matches its checksum."""


def capacity(width: int, height: int) -> int:
    """How many payload bytes fit in an RGB picture of this size."""
    return width * height * 3 // PER_BYTE - HEADER.size


def _or(a: bytes, b: bytes) -> bytes:
    """Byte-wise OR of two equal-length byte strings (done on big integers, so it runs in C)."""
    return (int.from_bytes(a, "big") | int.from_bytes(b, "big")).to_bytes(len(a), "big")


def hide(img: Image.Image, payload: bytes) -> Image.Image:
    """A copy of the picture with payload hidden in its pixels. Raises ValueError if it doesn't fit."""
    img = img.convert("RGB")
    if len(payload) > capacity(*img.size):
        raise ValueError("too big for this picture")
    data = HEADER.pack(MAGIC, VERSION, len(payload), hashlib.sha256(payload).digest()) + payload
    pixels = bytearray(img.tobytes())
    n = len(data) * PER_BYTE
    pieces = bytearray(n)
    for k in range(PER_BYTE):
        pieces[k::PER_BYTE] = data.translate(_SPLIT[k])
    pixels[:n] = _or(bytes(pixels[:n]).translate(_CLEAR), bytes(pieces))
    return Image.frombytes("RGB", img.size, bytes(pixels))


def _read(pixels: bytes, start: int, count: int) -> bytes:
    """count hidden bytes, starting at hidden byte number start."""
    low = pixels[start * PER_BYTE:(start + count) * PER_BYTE].translate(_LOW)
    if len(low) < count * PER_BYTE:
        raise DamagedPicture("the picture is smaller than its hidden data")
    out = bytes(count)
    for k in range(PER_BYTE):
        out = _or(out, low[k::PER_BYTE].translate(_SHIFT[k]))
    return out


def reveal(img: Image.Image) -> bytes | None:
    """The hidden payload, None if the picture has none, or DamagedPicture if it was altered."""
    pixels = img.convert("RGB").tobytes()
    if len(pixels) < HEADER.size * PER_BYTE:
        return None
    magic, version, length, digest = HEADER.unpack(_read(pixels, 0, HEADER.size))
    if magic != MAGIC:
        return None
    if version != VERSION or length > len(pixels) // PER_BYTE:
        raise DamagedPicture("unknown or damaged header")
    payload = _read(pixels, HEADER.size, length)
    if hashlib.sha256(payload).digest() != digest:
        raise DamagedPicture("checksum mismatch")
    return payload
