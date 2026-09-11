# lz4-nv

**Status: NOT IMPLEMENTED — interface only.**

Every public function below is published with its signature and its
effect row, and every body is `todo()`.  Installing this package works;
calling it panics with `not implemented`.

## What this is

LZ4's two formats, **decoded and encoded without performing anything**.
The block format is the compression algorithm — a token byte, a literal
run, a two-byte offset, a match copy — and the frame format is the
container that makes it a file: a descriptor, blocks with an optional
checksum each, an end mark, and an optional checksum over the whole
content.

The block decoder builds for a microcontroller, and there is a device
probe in `tests/` that proves it rather than a sentence that claims it.

Seven modules.

| surface | module | reach for it when |
| --- | --- | --- |
| the **device decoder** | `lz4core` | you are on a microcontroller, or you want the format's constants |
| the **block** | `lz4block` | you have a bare block and a buffer to put it in |
| the **frame reader** | `lz4read` | you have a `.lz4` and want its content |
| the **frame writer** | `lz4write` | you have content and want a `.lz4` |
| the **frame format** | `lz4frame` | you are reading a descriptor or a block size field |
| the **checksum** | `lz4xxh` | you want XXH32 on its own |
| the **faults** | `lz4error` | you are telling somebody why their file did not decode |

## Adding it, and checking it

```bash
novo pkg add lz4-nv             # into your novo.toml
novo pkg build                  # type- and effect-check the package
novo test --isolate tests/lz4frame_tests.nv
```

`novo test` is red today and that is the point of the release: every
assertion fails with `not implemented: lz4-nv.<module>.<fn>`.  They turn
green one at a time as bodies land.

## The one example that will work

```novo
use std.bytes
use lz4read

fn main() [io]
    match lz4read.decompress(bytes.zeros(0))
        Err(f) => println(f.message())
        Ok(b)  => println("${bytes.len(b)} byte(s)")
                  // : 0 byte(s)
```

## A block is not a file

This is the first thing to get right, and the most common way to be
unable to read a `.lz4`.

The **block format** is a compression algorithm and nothing else: no
magic, no length, no checksum, and — the part that matters —
**no record of how big its output will be**.  A block ends when its
bytes run out.  A bare block fed to `lz4read` is `Lz4BadMagic`; a frame
fed to `lz4block.decompress` decodes the magic number as a token.

So `lz4block.decompress` takes a `capacity`, the caller's own bound, and
a block that would exceed it is `Lz4OutputFull`.  There is no
`decompressed_size` in that module because there is nothing to read one
from.  The **frame format** is where a size comes from: its descriptor
declares a block maximum and may declare a content size, and `lz4read`
uses them so that a caller decoding a file does not have to guess.

`Lz4OutputFull` answers **false** to `lz4error.is_corrupt`, deliberately:
a buffer too small for a block is a sizing decision meeting a perfectly
good block, and a caller that read it as corruption would throw away data
it could have had by asking for more room.

## The load-bearing interface

Two of them, and the second is what the row on the grid is really about.

### `lz4read.feed` and `lz4read.finish` — a reader the host pumps

```novo norun:pseudo
var r = lz4read.reader()
let (r2, out) = lz4read.feed(r, chunk)      // as many times as you like
let tail = lz4read.finish(r2)!              // once, at end of stream
```

A `core` package's budget is no effects at all, so it may not read a
file, a socket or standard input — and a compressed stream is exactly
what a caller wants to stream.  The two are reconciled by a
**feed-and-drain state machine**: the host holds the stream, hands this
package whatever bytes it has, and gets back the content those bytes
produced plus a reader to hand the next chunk to.  A chunk may split
anything, and the reader carries what it could not finish into the next
call.

`lz4read.read_all` is the same machine with the pump written once:

```novo norun:pseudo
pub fn read_all<S: Read[e]>(src: S) -> Result<Bytes, Lz4Fault> [e]
```

The bound binds `Read`'s effect parameter and the clause uses it
(SPEC § 5.6), so the row means "whatever the impl behind `S` supplies" —
`[io]` for a file, nothing for an in-memory buffer — and the package
stays `core`.

### `lz4core.step` — a decoder a bootloader runs

```novo norun:pseudo
pub fn step(d: Lz4Dec, byte: Int, room: Int) -> Lz4Step
```

One compressed byte in, one action out: nothing, append this literal, or
copy this many bytes from this far back.  The state is a `@value` struct
that lives in the caller's stack frame with no allocation of any kind,
and the caller's loop is eight lines and holds no buffer of its own.

**`room` is why this signature is worth having.**  It is how many output
bytes the caller's buffer still has, and a step that would produce more
does not: the decoder faults with `fault_output_full` and answers
`action_none`.  An LZ4 block does not carry its output size, so a
decoder that trusted the block is one a malformed block can make write
past the end of a buffer — and a caller that passes the truth here
cannot be made to, by any input at all.

The consumer that makes this worth having is a **bootloader**.  A device
that updates itself over the air receives a compressed image, and the
part of it that decompresses runs before the application does: no heap,
a few kilobytes of stack, and an output that is the flash window it is
about to write.  `tests/embedded_probe.nv` is that loop, and the audit's
`core-embedded` row builds it for a Cortex-M4.

**The decoder owns no output buffer**, which is not a limitation it works
around but the shape the tier asks for: `@value` data is immutable
(SPEC § 14.3), so a fixed array inside one cannot be written into, and a
heap list is what `@tier(embedded)` refuses.  So `step` answers what to
do and the caller's own storage — a flash window, a RAM ring, a `Bytes`
on a host — is where it happens.  heapless-nv's `BoundedVec` has the
same shape for the same reason: it answers the index to write at and
stores nothing.

**A copy may overlap its own source**, and that is not a bug to guard
against — it is how LZ4 encodes a run.  An offset of 1 with a length of
100 is one byte repeated a hundred times, so the copy has to be byte by
byte forwards; a wide move would produce different output for exactly
the inputs the encoder likes best.  The probe's loop shows the shape.

## Why there are two decoders

`lz4block` speaks `Bytes`, and `Bytes` does not link at the embedded
tier: the embedded runtime defines no `novo_bytes_*` symbol, and one
host-only function anywhere in a compilation unit is an undefined symbol
on a device whether or not the firmware calls it.  So the half a device
uses is its own module and takes and returns integers, and the host half
is `lz4core` with the loop written once.  base64-nv and bitstream-nv
have the same split for the same reason.

## Block independence is the flag that costs something

Clear, and each block may match into the 64 KiB before it: a few percent
better, and the frame must be decoded in order and cannot be started in
the middle or decoded in parallel.  Set, and each block stands alone.

The format makes it a bit in FLG.  This package makes it a field on
`Lz4FrameHeader` and says what it costs, because it is the only
descriptor option whose consequence is not local — a caller writing a
log something will seek into wants it set, and a caller writing a
tarball wants it clear.

It is also the same mechanism as a dictionary: `lz4read.with_dictionary`
and `lz4core.start_after` both say "there are this many bytes before the
output, and a match may reach into them".  There is no separate
dictionary machinery because the format needs none.

## What the encoder will and will not do

One greedy hash-chain match finder — hash four bytes, walk the chain as
far as `depth` allows, take the longest match found, emit it.  Not a
lazy matcher and not an optimal parser.  Blocks are the descriptor's
maximum or the content, whichever is smaller; no content-aware
splitting.

The table is the **caller's**: `lz4block.table(log)` sizes it, and
`with_depth` is the second knob, because a small table with a long walk
and a large table with a short one are different points on the curve.
12 is what the reference encoder's fast mode uses and fits in a
processor's cache; 16 finds more matches and does not.

A block that did not compress is written **stored**, with the top bit of
its size field set.  That is not a failure — it is the format's answer
for incompressible data, and it is what makes `compress_bound` and
`frame_bound` real bounds rather than hopes.

## What is the specification, and what is this package's choice

**The LZ4 block and frame format specifications, and binding**: the
token's two nibbles, the 255-continuation lengths, the two-byte offset,
the four-byte minimum match, the end-of-block restrictions, all three
magics, FLG and BD's bit layouts, the four block maxima, the header
checksum being the second byte of an XXH32, the block size field's
stored bit, the four-byte end mark, and both checksums.

**This package's choice**: `capacity` being a parameter rather than a
default; the `10 ..= 20` range on the table log; refusing the legacy
frame by name rather than decoding it; keeping only the most recent
skippable frame; and `with_strict` being off by default.

## What this package does not depend on

**Not bitstream-nv**, and this is the deliberate one.  The grid's plan
expected both compressors on it to take the shared bit reader.  zstd-nv
does.  LZ4 does not, because **there is no bit stream in LZ4**: a
sequence is a token BYTE whose two nibbles are masked out, a length is a
run of whole bytes, an offset is two whole bytes, and FLG and BD are
single bytes read with a shift and an and.  Nothing in the format is
read at a boundary that is not a byte boundary, so a bit reader here
would be a dependency every consumer downloads and no function uses.

No second bit reader is declared either — there is nothing for one to
do.

**No xxhash dependency**, because there is no xxhash package on the
registry — searched before writing one.  `lz4xxh` is XXH32 and nothing
else, prefixed so that it and zstd-nv's XXH64 can be in one program.
Two copies of one algorithm family on one registry is a duplication with
an obvious fix, and this package's lane report asks for an `xxhash-nv`
row on the grid.

**No CRC**, and `crc-nv` is not a substitute: a CRC and a
non-cryptographic hash are different families chosen for different
reasons, and LZ4 specifies XXH32.

## Naming

Every public type and every enum variant in this package starts `Lz4`,
and every module file starts `lz4`.  That is not decoration: struct and
enum identity is keyed by **name** across a whole assembly, dependencies
included, so two packages that both declare `Frame` cannot be used by
one program.  The rule covers variant names, which is why the faults are
`Lz4ZeroOffset` and `Lz4OutputFull` rather than the short nouns, and why
the layer seam is `Lz4SourceFailed` rather than `Transport` or
`SourceFailed`, both of which the registry already has.

It bites inside a package too: `Lz4FrameKind` owns `Lz4LegacyFrame` and
the fault for meeting one is `Lz4LegacyUnsupported`, because two
variants spelled the same are ambiguous at every call site even when
only one type could be meant.

## The reference implementation

[lz4](https://github.com/lz4/lz4), and its two format specifications.
The reference corpus is the oracle: when the bodies land, each of its
blocks is decoded and each round trip checked against `lz4` itself, as a
generated run beside the two suites in `tests/`.

Apache-2.0.
