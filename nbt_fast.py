"""Fast extraction of SkyBlock item IDs from auction `item_bytes` payloads.

The payload is a base64-encoded, gzip-compressed NBT blob. We don't need a full
NBT parse; we only want `ExtraAttributes.id`. Scanning the decompressed bytes
for the marker tags is ~100x faster than a generic NBT library and avoids a
heavy dependency.

NBT encoding we rely on:
    TAG_Compound (0x0a) <name-len:short> <name-bytes> ...
    TAG_String   (0x08) <name-len:short> <name-bytes> <val-len:short> <val>
"""

import base64
import gzip
import struct

_EA_MARKER = b"\x0a\x00\x0fExtraAttributes"  # TAG_Compound, name length 15
_ID_MARKER = b"\x08\x00\x02id"               # TAG_String,   name length 2


def extract_item_id(item_bytes_b64):
    if not item_bytes_b64:
        return None
    try:
        raw = base64.b64decode(item_bytes_b64)
        data = gzip.decompress(raw)
    except (ValueError, OSError):
        return None

    ea = data.find(_EA_MARKER)
    if ea < 0:
        return None
    pos = data.find(_ID_MARKER, ea)
    if pos < 0:
        return None

    start = pos + len(_ID_MARKER)
    if start + 2 > len(data):
        return None
    (length,) = struct.unpack(">H", data[start : start + 2])
    end = start + 2 + length
    if end > len(data):
        return None
    return data[start + 2 : end].decode("utf-8", errors="ignore") or None
