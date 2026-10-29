# A small reference implementation of XXH32, the LZ4 block format and the LZ4
# frame format, written from the specifications (lz4_Block_format.md and
# lz4_Frame_format.md of the LZ4 project, and the XXH32 specification).  The
# test vectors under tests/ are produced with it.  It prefers clarity to speed.
import struct

M32 = 0xFFFFFFFF
P1, P2, P3, P4, P5 = 2654435761, 2246822519, 3266489917, 668265263, 374761393

def rotl(x, n):
    return ((x << n) | (x >> (32 - n))) & M32

def xxh32(data, seed=0):
    n = len(data)
    i = 0
    if n >= 16:
        v1 = (seed + P1 + P2) & M32
        v2 = (seed + P2) & M32
        v3 = seed & M32
        v4 = (seed - P1) & M32
        while i + 16 <= n:
            for k, name in enumerate("1234"):
                w = struct.unpack_from("<I", data, i + 4 * k)[0]
                v = (v1, v2, v3, v4)[k]
                v = (rotl((v + w * P2) & M32, 13) * P1) & M32
                if k == 0: v1 = v
                elif k == 1: v2 = v
                elif k == 2: v3 = v
                else: v4 = v
            i += 16
        h = (rotl(v1, 1) + rotl(v2, 7) + rotl(v3, 12) + rotl(v4, 18)) & M32
    else:
        h = (seed + P5) & M32
    h = (h + n) & M32
    while i + 4 <= n:
        w = struct.unpack_from("<I", data, i)[0]
        h = (rotl((h + w * P3) & M32, 17) * P4) & M32
        i += 4
    while i < n:
        h = (rotl((h + data[i] * P5) & M32, 11) * P1) & M32
        i += 1
    h ^= h >> 15; h = (h * P2) & M32
    h ^= h >> 13; h = (h * P3) & M32
    h ^= h >> 16
    return h

def _length_bytes(n):
    out = bytearray()
    while n >= 255:
        out.append(255)
        n -= 255
    out.append(n)
    return bytes(out)

def _sequence(lits, match):
    """One sequence.  `match` is None for the last sequence or (offset, length)."""
    ll = len(lits)
    tok = (min(ll, 15) << 4)
    if match is not None:
        tok |= min(match[1] - 4, 15)
    out = bytearray([tok])
    if ll >= 15:
        out += _length_bytes(ll - 15)
    out += lits
    if match is not None:
        out += struct.pack("<H", match[0])
        if match[1] - 4 >= 15:
            out += _length_bytes(match[1] - 4 - 15)
    return bytes(out)

def block_encode(data, prefix=b""):
    """Greedy encoder obeying the end-of-block rules: the last 5 bytes are
    literals and no match starts in the last 12 bytes.  `prefix` is history a
    match may reach into."""
    buf = prefix + data
    base = len(prefix)
    n = len(buf)
    out = bytearray()
    anchor = base
    i = base
    table = {}
    for j in range(max(0, base - 65535), base):
        if j + 4 <= n:
            table[bytes(buf[j:j + 4])] = j
    limit = n - 12          # a match may start only before this position
    while i < limit:
        key = bytes(buf[i:i + 4])
        cand = table.get(key)
        table[key] = i
        if cand is not None and i - cand <= 65535 and cand < i:
            ml = 4
            while i + ml < n - 5 and buf[cand + ml] == buf[i + ml]:
                ml += 1
            out += _sequence(buf[anchor:i], (i - cand, ml))
            for j in range(i + 1, min(i + ml, limit)):
                table[bytes(buf[j:j + 4])] = j
            i += ml
            anchor = i
        else:
            i += 1
    out += _sequence(buf[anchor:n], None)
    return bytes(out)

def block_decode(block, prefix=b"", capacity=None):
    buf = bytearray(prefix)
    base = len(prefix)
    i = 0
    n = len(block)
    while i < n:
        tok = block[i]; i += 1
        ll = tok >> 4
        if ll == 15:
            while True:
                b = block[i]; i += 1
                ll += b
                if b != 255: break
        buf += block[i:i + ll]
        i += ll
        if i >= n:
            break
        off = block[i] | (block[i + 1] << 8); i += 2
        ml = tok & 15
        if ml == 15:
            while True:
                b = block[i]; i += 1
                ml += b
                if b != 255: break
        ml += 4
        assert 0 < off <= len(buf)
        for _ in range(ml):
            buf.append(buf[-off])
    return bytes(buf[base:])

FRAME_MAGIC = 0x184D2204

def frame_header(block_max_code=4, independent=True, block_checksum=False,
                 content_checksum=True, content_size=None, dict_id=None):
    flg = (1 << 6) | (int(independent) << 5) | (int(block_checksum) << 4) \
        | (int(content_size is not None) << 3) | (int(content_checksum) << 2) \
        | int(dict_id is not None)
    bd = block_max_code << 4
    desc = bytes([flg, bd])
    if content_size is not None:
        desc += struct.pack("<Q", content_size)
    if dict_id is not None:
        desc += struct.pack("<I", dict_id)
    hc = (xxh32(desc) >> 8) & 0xFF
    return struct.pack("<I", FRAME_MAGIC) + desc + bytes([hc])

BLOCK_SIZES = {4: 65536, 5: 262144, 6: 1048576, 7: 4194304}

def frame_encode(data, block_max_code=4, independent=True, block_checksum=False,
                 content_checksum=True, content_size=False, dict_id=None,
                 compress=True):
    size = BLOCK_SIZES[block_max_code]
    out = bytearray(frame_header(block_max_code, independent, block_checksum,
                                 content_checksum, len(data) if content_size else None, dict_id))
    pos = 0
    history = b""
    while pos < len(data):
        chunk = data[pos:pos + size]
        pos += len(chunk)
        enc = block_encode(chunk, b"" if independent else history[-65535:]) if compress else None
        if enc is None or len(enc) >= len(chunk):
            body = chunk
            field = len(chunk) | 0x80000000
        else:
            body = enc
            field = len(enc)
        out += struct.pack("<I", field) + body
        if block_checksum:
            out += struct.pack("<I", xxh32(body))
        history += chunk
    out += struct.pack("<I", 0)
    if content_checksum:
        out += struct.pack("<I", xxh32(data))
    return bytes(out)

def frame_decode(frame):
    """Decode one standard frame, checking every checksum; returns the content."""
    assert struct.unpack_from("<I", frame, 0)[0] == FRAME_MAGIC
    flg, bd = frame[4], frame[5]
    assert flg >> 6 == 1 and not (flg & 2) and not (bd & 0x8F)
    independent, bchk, has_size, cchk, has_dict = (flg >> 5) & 1, (flg >> 4) & 1, (flg >> 3) & 1, (flg >> 2) & 1, flg & 1
    pos = 6
    size = None
    if has_size:
        size = struct.unpack_from("<Q", frame, pos)[0]; pos += 8
    if has_dict:
        pos += 4
    assert frame[pos] == (xxh32(frame[4:pos]) >> 8) & 0xFF, "header checksum"
    pos += 1
    out = b""
    while True:
        field = struct.unpack_from("<I", frame, pos)[0]; pos += 4
        if field == 0:
            break
        n = field & 0x7FFFFFFF
        body = frame[pos:pos + n]; pos += n
        if bchk:
            assert struct.unpack_from("<I", frame, pos)[0] == xxh32(body), "block checksum"
            pos += 4
        if field & 0x80000000:
            out += body
        else:
            hist = b"" if independent else out[-65535:]
            out += block_decode(body, hist)
    if cchk:
        assert struct.unpack_from("<I", frame, pos)[0] == xxh32(out), "content checksum"
        pos += 4
    assert pos == len(frame)
    if size is not None:
        assert size == len(out)
    return out

if __name__ == "__main__":
    assert xxh32(b"") == 0x02CC5D05
    assert xxh32(b"abc") == 0x32D153FF
    assert xxh32(b"Nobody inspects the spammish repetition") == 0xE2293B2F
    assert frame_encode(b"").hex() == "04224d186440a700000000055dcc02", frame_encode(b"").hex()
    for data in (b"", b"a", b"hello hello hello hello hello hello", bytes(range(256)) * 20, b"abc" * 5000):
        assert block_decode(block_encode(data)) == data
    for kw in ({}, {"independent": False}, {"block_checksum": True}, {"content_size": True, "dict_id": 7}):
        for data in (b"", b"x", bytes(range(256)) * 600, b"abcabcabd" * 30000):
            assert frame_decode(frame_encode(data, **kw)) == data
    print("lz4ref self-checks pass")
