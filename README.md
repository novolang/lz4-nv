# lz4-nv

LZ4 is a lossless compression algorithm built for speed. It has two formats,
both specified at [lz4/lz4](https://github.com/lz4/lz4/tree/dev/doc): the *block
format*, which is the algorithm itself, and the *frame format*, which is the
container that makes a block a file. This package reads and writes both in
novo-lang, and performs no input or output itself.

The block decoder builds for a microcontroller, and a probe program in `tests/`
builds it for one.

## What LZ4 is

**The block format** encodes a sequence of *tokens*. A token is one byte whose
two nibbles hold a literal-run length and a match length; a length that does not
fit in a nibble continues in whole bytes of 255. After the literals comes a
two-byte offset saying how far back to copy from, and then the match. The
minimum match is four bytes and the largest offset is 65535.

A block carries no magic number, no length, no checksum and **no record of how
big its output will be**. It ends when its bytes run out.

**The frame format** wraps blocks into a file. It has a magic number, a
*descriptor* holding flags and a block-maximum code, then a sequence of blocks
each with a four-byte size field, an optional per-block checksum, a four-byte end
mark, and an optional checksum over the whole content. The checksums are XXH32.

| Value | Size |
| --- | --- |
| Token | 1 byte |
| Offset | 2 bytes |
| Minimum match | 4 bytes |
| Largest offset | 65535 bytes |
| Frame end mark | 4 bytes |
| Block and content checksum | 4 bytes each |

## Install

```
novo pkg add lz4-nv
```

## Example

```novo
use std.bytes
use lz4read

fn main() [io]
    let frame = bytes.from_hex("04224d186440a70f0000006e68656c6c6f20060050776f726c6400000000e5fc6ad1") ?? bytes.zeros(0)
    match lz4read.decompress(frame)
        Err(f) => println(f.message())
        Ok(b)  => println(bytes.to_str(b))        // hello hello hello hello world
```

`decompress` returns nothing until the end mark and both checksums have been
verified, so an `Ok` means the content is what was compressed.

Build and test with:

```
novo pkg build                  # type- and effect-check the package
novo test                       # run the suites in tests/
```

## What the package contains

| Module | Contents | Builds for a microcontroller |
| --- | --- | --- |
| `lz4core` | The block decoder as one byte at a time, with its state in a plain value struct, and the format's constants. | yes |
| `lz4block` | The block over `Bytes`: `decompress` into a buffer you sized, `compress` with a match table you sized, and `compress_bound`. | no |
| `lz4read` | The frame reader: `feed` and `finish`, the one-shot `decompress`, `read_all` over a stream you supply, and the frame's declared size. | no |
| `lz4write` | The frame writer: `push` and `close`, the one-shot `compress`, `frame_bound`, and skippable frames. | no |
| `lz4frame` | The frame format as values: the three magic numbers, the descriptor, the block maximum codes, and the block size field. | no |
| `lz4xxh` | XXH32, which the descriptor, block and content checksums use. | no |
| `lz4error` | `Lz4Fault`, its message, its offset, and the two questions `is_incomplete` and `is_corrupt`. | no |

The package has no dependencies. No function opens a file, reads a clock or
waits for anything.

The one function that meets a stream charges its caller rather than declaring an
effect of its own:

```novo ignore
pub fn read_all<S: Read[e]>(src: S) -> Result<Bytes, Lz4Fault> [e]
```

A file charges `[io]`; an in-memory buffer charges nothing.

## How to choose an entry point

**You have a `.lz4` file: use `lz4read`.** `lz4read.decompress` for a whole
file in memory; `reader`, `feed` and `finish` when the bytes arrive in pieces.

```novo ignore
var r = lz4read.reader()
let (r2, out) = lz4read.feed(r, chunk)      // as many times as you like
let tail = lz4read.finish(r2)!              // once, at end of stream
```

A chunk may split anything, and the reader carries what it could not finish into
the next call. It holds a descriptor, a block with its size field and checksum,
or a skippable frame until the whole item has arrived, and releases a block's
content when the block is complete. A block is at most the descriptor's
maximum, so the reader holds at most that much; a skippable frame is held whole.

**You are producing a `.lz4`: use `lz4write`.** `compress` for a whole buffer;
`writer`, `push` and `close` to stream.

**You have a bare block: use `lz4block`.** See "A block is not a file".

**You are on a microcontroller: use `lz4core`.** See "Running on a
microcontroller".

## A block is not a file

This is the commonest way to be unable to read a `.lz4`.

A bare block fed to `lz4read` is `Lz4BadMagic`. A frame fed to
`lz4block.decompress` decodes the magic number as a token.

Because a block carries no output size, `lz4block.decompress` takes a
`capacity` — the caller's own bound — and a block that would exceed it is
`Lz4OutputFull`. There is no `decompressed_size` in that module, because there
is nothing to read one from. The frame format is where a size comes from: its
descriptor declares a block maximum and may declare a content size, and
`lz4read` uses both so a caller decoding a file does not have to guess.

`Lz4OutputFull` answers **false** to `lz4error.is_corrupt`. A buffer too small
for a block is a sizing decision meeting a perfectly good block, and a caller
that read it as corruption would throw away data it could have had by asking for
more room.

## Running on a microcontroller

novo-lang lets a package state which of its modules can run on a device with no
heap allocator, and the registry checks that claim by compiling a probe program
for a Cortex-M4. Here the claim covers `lz4core`.

```novo ignore
pub fn step(d: Lz4Dec, byte: Int, room: Int) -> Lz4Step
```

One compressed byte in, one action out: do nothing, append this literal, or copy
this many bytes from this far back. The state is a plain value struct that lives
in the caller's stack frame with no allocation of any kind, and the caller's loop
is eight lines and holds no buffer of its own.

**`room` is how many output bytes the caller's buffer still has, and a step that
would produce more does not.** The decoder records `fault_output_full` and
answers `action_none`. An LZ4 block does not carry its output size, so a decoder
that trusted the block is one a malformed block can make write past the end of a
buffer. A caller that passes the truth here cannot be made to, by any input at
all.

The consumer this exists for is a bootloader. A device that updates itself over
the air receives a compressed image, and the part that decompresses runs before
the application does: no heap, a few kilobytes of stack, and an output that is
the flash window it is about to write. `tests/embedded_probe.nv` is that loop.

**The decoder owns no output buffer.** A plain value struct is immutable
(SPEC section 14.3), so a fixed array inside one cannot be written into, and a
heap list is what a device with no allocator refuses. `step` therefore answers
what to do, and the caller's own storage — a flash window, a RAM ring, a `Bytes`
on a host — is where it happens.

The package's manifest names every other module as a host module, so the registry
shows the microcontroller tier for `lz4core` only.

`lz4block` speaks `Bytes`, and `Bytes` does not link on such a device: the
embedded runtime defines no symbol for it, and one host-only function anywhere
in a compilation unit is an undefined symbol at link time whether or not the
firmware calls it. That is why the two decoders are two modules.

## The rules a user needs

1. **A copy may overlap its own source, and that is how LZ4 encodes a run.** An
   offset of 1 with a length of 100 is one byte repeated a hundred times, so the
   copy has to be byte by byte, forwards. A wide move would produce different
   output for exactly the inputs the encoder likes best.
2. **Block independence is the one descriptor option whose consequence is not
   local.** Cleared, each block may match into the 64 KiB before it: a few
   percent smaller, and the frame must be decoded in order, cannot be started in
   the middle, and cannot be decoded in parallel. Set, each block stands alone.
   A caller writing a log something will seek into wants it set; a caller
   writing an archive wants it cleared.
3. **A dictionary is the same mechanism.** `lz4read.with_dictionary` and
   `lz4core.start_after` both say "there are this many bytes before the output,
   and a match may reach into them". There is no separate dictionary machinery
   because the format needs none. A reader given a dictionary uses it as the
   history of every block of an independent frame, and as the start of the
   window of a linked one. A frame that names a dictionary identifier is
   refused with `Lz4DictionaryMissing` when none was supplied.
4. **A block that did not compress is written stored**, with the top bit of its
   size field set. That is the format's answer for incompressible data, and it
   is what makes `lz4block.compress_bound` and `lz4write.frame_bound` real
   bounds rather than hopes.
5. **A block must end the way the format says.** Unless the block holds only
   literals, its last sequence must have at least five literals, and its last
   match must start at least twelve bytes before the end. `lz4core.finish` and
   every decoder above it answer `Lz4BadBlockEnd` for a block that breaks either
   rule.
6. **`lz4read.with_strict` is off by default**, so trailing bytes after the end
   mark are accepted. Turning it on makes them `Lz4TrailingBytes(offset)`.
7. **Output arrives a block at a time, and is verified in stages.** A block
   checksum is checked before the block is decoded. The content checksum and the
   declared size are checked at the end mark, so the bytes `feed` returned are
   known to be the content only after a `finish` that answers `Ok`.
8. **Every fault carries the byte offset where decoding stopped.**
   `lz4error.offset_of` reads it out. `lz4error.is_incomplete` distinguishes a
   stream that simply stopped from one that is wrong.
9. **Every public type and variant in this package starts `Lz4`.** Type and
   variant names are unique across a whole program, dependencies included, so
   two packages that both declared `Frame` could not be used together. That is
   also why the faults are `Lz4ZeroOffset` and `Lz4OutputFull` rather than the
   short nouns.

The faults are `Lz4BadMagic`, `Lz4BadVersion`, `Lz4ReservedBitSet`,
`Lz4BadHeaderChecksum`, `Lz4BadBlockMaxSize`, `Lz4BlockTooLarge`,
`Lz4ZeroOffset`, `Lz4OffsetTooLarge`, `Lz4OutputFull`, `Lz4BadBlockEnd`,
`Lz4BadBlockChecksum`, `Lz4BadContentChecksum`, `Lz4ContentSizeMismatch`,
`Lz4DictionaryMissing`, `Lz4TruncatedStream`, `Lz4TrailingBytes`,
`Lz4LegacyUnsupported`, `Lz4SourceFailed` and `Lz4BadParameter`. Each carries
the numbers that diagnose it.

## What the encoder does

One greedy hash-chain match finder: hash four bytes, walk the chain as far as
`depth` allows, take the longest match found, emit it. It is not a lazy matcher
and not an optimal parser. Blocks are the descriptor's maximum or the content,
whichever is smaller, with no content-aware splitting.

The match table is the caller's. `lz4block.table(log)` sizes it and `with_depth`
is the second setting, because a small table with a long walk and a large table
with a short one are different points on the same curve. A log of 12 is what the
reference encoder's fast mode uses and fits in a processor's cache; 16 finds
more matches and does not. The accepted range is 10 to 20.

## What is not included

- **The legacy frame format.** It is recognised and refused by name, as
  `Lz4LegacyUnsupported`, rather than decoded.
- **More than one remembered skippable frame.** `lz4read.last_skippable` keeps
  the most recent.
- **A lazy or optimal match parser.** See "What the encoder does".
- **A cyclic redundancy check.** LZ4 specifies XXH32, and a CRC is a different
  family chosen for different reasons.
- **A shared bit-reader dependency.** There is no bit stream in LZ4. A token is
  a whole byte whose nibbles are masked out, a length is a run of whole bytes,
  an offset is two whole bytes, and the descriptor's flag bytes are read with a
  shift and a mask. Nothing in the format is read at a boundary that is not a
  byte boundary.

## What is specification and what is this package's choice

**The LZ4 block and frame format specifications, and binding on this package:**
the token's two nibbles, the 255-continuation lengths, the two-byte offset, the
four-byte minimum match, the end-of-block restrictions, all three magic numbers,
the flag and block-descriptor bit layouts, the four block maxima, the header
checksum being the second byte of an XXH32, the block size field's stored bit,
the four-byte end mark, and both checksums.

**This package's own choices:** `capacity` being a parameter rather than a
default; the 10-to-20 range on the table log; refusing the legacy frame by name
rather than decoding it; keeping only the most recent skippable frame;
`with_strict` being off by default; refusing a block that breaks the
end-of-block rules, which a decoder is free to accept; holding an item until
the whole of it has arrived; and using a supplied dictionary as the history of
every block of an independent frame.

## Related packages

- [zstd-nv](https://novo-lang.org/packages/zstd-nv) is Zstandard: slower to
  compress, considerably smaller output, and a bit-level format. Use LZ4 when
  throughput matters more than ratio.
- [flate-nv](https://novo-lang.org/packages/flate-nv) is DEFLATE, gzip and zlib.

## Test vectors

`tests/vectors/lz4ref.py` is a short implementation of XXH32 and of the LZ4
block and frame formats, written from the specifications. Its XXH32 is checked
against the published values 0x02CC5D05, 0x32D153FF and 0xE2293B2F, and its
empty frame against the bytes the `lz4` command-line tool writes for an empty
input. `tests/vectors/generate.py` uses it to write
`tests/generated_vectors_tests.nv`: XXH32 over lengths from 0 to 1000, blocks
that exercise long literal runs, long matches, overlapping copies and offsets
near 65535, and frames under seven descriptor combinations, including linked
blocks, block checksums, a declared size, 256 KiB blocks and a dictionary
identifier. The decoder is tested against every one of them.

The blocks that `lz4block.compress` writes and the frames that `lz4write` writes
were each decoded by the reference implementation in `lz4ref.py` while the
package was written, with every checksum checked.

The suites also hold blocks written out by hand from the block format document,
and one test for every refusal: truncated input, an offset beyond the start, a
zero offset, a bad magic number, a bad descriptor checksum, a bad block checksum,
a bad content checksum, a wrong declared size, a missing dictionary and a
stream that stops at each of several points.

## Licence

Apache-2.0. See `LICENSE`.
