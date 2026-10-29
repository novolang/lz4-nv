# Writes ../generated_vectors_tests.nv: XXH32 values, LZ4 blocks and LZ4
# frames produced by lz4ref.py, an implementation written from the format
# specifications (lz4_Block_format.md, lz4_Frame_format.md, the XXH32
# specification).  Run with `python3 -I generate.py` from this directory;
# the output is committed.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lz4ref import *

TEXT = b"the quick brown fox jumps over the lazy dog; pack my box with five dozen liquor jugs. "

def recipe(n):
    """The same bytes as `text_of` in the generated test file."""
    return bytes(TEXT[(i + (i // 997) * 3) % len(TEXT)] for i in range(n))

def noise(n):
    out = bytearray()
    x = 12345
    for _ in range(n):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        out.append((x >> 16) & 255)
    return bytes(out)

def q(s): return '"' + s + '"'

def xxh_rows():
    rows = []
    for n in [0, 1, 3, 4, 5, 15, 16, 17, 31, 32, 33, 100, 1000]:
        data = noise(n)
        rows.append((data.hex(), xxh32(data)))
    rows.append((b"Nobody inspects the spammish repetition".hex(), xxh32(b"Nobody inspects the spammish repetition")))
    return rows

def block_inputs():
    return [
        b"",
        b"a",
        b"abcdefghijkl",                       # no match possible
        b"a" * 100,                            # one literal and an overlapping run
        b"abcd" * 50,
        b"abcabcabcabc" * 30 + b"tail-literals",
        noise(300),                            # long literal run, continuation bytes
        noise(20) + b"x" * 600 + noise(30),    # match length with continuation bytes
        recipe(2000),
        noise(100) + recipe(70000),    # offsets near the 64 KiB limit
    ]

def spec_for(d):
    if len(d) <= 700:
        return d.hex()
    if d == recipe(len(d)):
        return f"text:{len(d)}"
    assert d == noise(100) + recipe(len(d) - 100), len(d)
    return f"noise:100+text:{len(d) - 100}"

def block_rows():
    return [(spec_for(d), block_encode(d).hex()) for d in block_inputs()]

FRAME_CONFIGS = [
    dict(),
    dict(independent=False),
    dict(block_checksum=True),
    dict(content_checksum=False),
    dict(content_size=True),
    dict(independent=False, block_checksum=True, content_size=True),
    dict(block_max_code=5),
]

def frame_rows():
    rows = []
    specs = [("hex", b""), ("hex", b"x"), ("hex", b"hello hello hello hello world"),
             ("text", 150000), ("noise", 3000)]
    for kind, v in specs:
        data = v if kind == "hex" else (recipe(v) if kind == "text" else noise(v))
        spec = data.hex() if kind == "hex" else f"{kind}:{v}"
        for cfg in FRAME_CONFIGS:
            fr = frame_encode(data, **cfg)
            rows.append((spec, cfg, fr))
    # one frame that declares a dictionary id; its blocks do not use it
    data = recipe(5000)
    rows.append((f"text:5000", dict(dict_id=7), frame_encode(data, dict_id=7)))
    return rows

def cfg_text(cfg):
    keys = ["independent", "block_checksum", "content_checksum", "content_size", "dict_id", "block_max_code"]
    d = dict(independent=True, block_checksum=False, content_checksum=True, content_size=False, dict_id=0, block_max_code=4)
    d.update({k: (v if v is not None else 0) for k, v in cfg.items()})
    return f'{int(d["independent"])}{int(d["block_checksum"])}{int(d["content_checksum"])}{int(d["content_size"])}{d["block_max_code"]}{d["dict_id"]}'

def emit():
    L = []
    w = L.append
    w("// generated_vectors_tests.nv — expected values produced by vectors/generate.py.")
    w("//")
    w("// Do not edit by hand: run `python3 -I generate.py` in tests/vectors.  The values")
    w("// come from lz4ref.py, written from the XXH32 specification and the LZ4 block and")
    w("// frame format documents; its XXH32 is checked against the published values")
    w("// 0x02CC5D05, 0x32D153FF and 0xE2293B2F, and its empty frame against the bytes")
    w("// the `lz4` tool writes.")
    w("")
    w("use std.bytes")
    w("use std.test")
    w("use lz4xxh")
    w("use lz4block")
    w("use lz4read")
    w("use std.list")
    w("use std.str")
    w("")
    w("fn hex(s: Str) -> Bytes")
    w("    bytes.from_hex(s) ?? bytes.zeros(0)")
    w("")
    w("// The patterns the larger inputs are made of, the same as vectors/generate.py's.")
    w("fn text_of(n: Int) -> Bytes")
    w('    let t = bytes.from_str("the quick brown fox jumps over the lazy dog; pack my box with five dozen liquor jugs. ")')
    w("    var b = bytes.zeros(n)")
    w("    for i in 0..n")
    w("        bytes.set_u8(b, i, bytes.byte_at(t, (i + (i / 997) * 3) % bytes.len(t)) ?? 0)")
    w("    b")
    w("")
    w("fn noise_of(n: Int) -> Bytes")
    w("    var b = bytes.zeros(n)")
    w("    var x = 12345")
    w("    for i in 0..n")
    w("        x = (x * 1103515245 + 12345) & 0x7fffffff")
    w("        bytes.set_u8(b, i, (x >> 16) & 255)")
    w("    b")
    w("")
    w("// Either a hex string, or `text:N` or `noise:N` for N bytes of a pattern, or")
    w("// several of those joined by `+`.")
    w("fn input_of(spec: Str) -> Bytes")
    w("    var parts: [Bytes] = []")
    w('    for piece in str.split(spec, "+")')
    w('        if str.starts_with(piece, "text:")')
    w('            list.push(parts, text_of(str.to_int(str.slice(piece, 5, str.len(piece))) ?? 0))')
    w('        else if str.starts_with(piece, "noise:")')
    w('            list.push(parts, noise_of(str.to_int(str.slice(piece, 6, str.len(piece))) ?? 0))')
    w("        else")
    w("            list.push(parts, hex(piece))")
    w("    bytes.concat(parts)")
    w("")
    w("// input, XXH32 of the input.")
    w("fn xxh_rows() -> [[Str]]")
    w("    [")
    for h, v in xxh_rows():
        w(f"        [{q(h)}, {q(str(v))}],")
    w("    ]")
    w("")
    w("// input, block.")
    w("fn block_rows() -> [[Str]]")
    w("    [")
    for h, b in block_rows():
        w(f"        [{q(h)}, {q(b)}],")
    w("    ]")
    w("")
    w("// input spec, configuration, frame.  The configuration is six digits and a number:")
    w("// independent, block checksum, content checksum, declared size, block size code,")
    w("// dictionary id.")
    w("fn frame_rows() -> [[Str]]")
    w("    [")
    for spec, cfg, fr in frame_rows():
        w(f"        [{q(spec)}, {q(cfg_text(cfg))}, {q(fr.hex())}],")
    w("    ]")
    w("")
    w('''@test
fn test_xxh32_matches_the_reference_for_every_length() [io]
    for r in xxh_rows()
        let data = hex(r[0])
        test.case("${bytes.len(data)} bytes")
        test.assert_eq(lz4xxh.hash(data), str.to_int(r[1]) ?? -1)
        test.case("fed in pieces of 1, 7 and 16 bytes")
        for step in [1, 7, 16]
            var h = lz4xxh.start(0)
            var at = 0
            while at < bytes.len(data)
                let end = if at + step < bytes.len(data) then at + step else bytes.len(data)
                h = lz4xxh.feed(h, bytes.slice(data, at, end))
                at = end
            test.assert_eq(lz4xxh.finish(h), str.to_int(r[1]) ?? -1)

@test
fn test_blocks_from_the_reference_encoder_decode_to_their_input() [io]
    for r in block_rows()
        let plain = input_of(r[0])
        test.case("a block of ${bytes.len(hex(r[1]))} bytes for ${bytes.len(plain)}")
        match lz4block.decompress(hex(r[1]), bytes.len(plain) + 10)
            Ok(b) =>
                test.assert_eq(bytes.len(b), bytes.len(plain))
                test.assert_eq(lz4xxh.hash(b), lz4xxh.hash(plain))
            Err(e) => test.fail(e.message())

@test
fn test_our_blocks_are_the_reference_encoders_on_inputs_without_hash_collisions() [io]
    for r in block_rows()
        let plain = input_of(r[0])
        if bytes.len(plain) < 2000
            test.case("${bytes.len(plain)} bytes")
            match lz4block.table(16)
                Err(e) => test.fail(e.message())
                Ok(t) =>
                    match lz4block.compress(plain, t)
                        Ok(c) => test.assert_eq_str(bytes.to_hex(c.data), r[1])
                        Err(e) => test.fail(e.message())

@test
fn test_frames_from_the_reference_encoder_decode_to_their_input() [io]
    for r in frame_rows()
        let plain = input_of(r[0])
        test.case("${r[0]} under ${r[1]}: ${bytes.len(hex(r[2]))} bytes")
        let dict = if str.ends_with(r[1], "7") then bytes.from_str("a dictionary") else bytes.zeros(0)
        let reader = lz4read.with_dictionary(lz4read.reader(), dict)
        let fed = lz4read.feed(reader, hex(r[2]))
        match lz4read.finish(fed.0)
            Ok(_) => test.assert_eq(lz4xxh.hash(fed.1), lz4xxh.hash(plain))
            Err(e) => test.fail(e.message())
        test.assert_eq(bytes.len(fed.1), bytes.len(plain))''')
    return "\n".join(L) + "\n"

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "generated_vectors_tests.nv")
    open(out, "w").write(emit())
    print("wrote", os.path.normpath(out))
