# Changelog

Every published version, newest first.  This file is on the publish
allow-list, so it travels with the package: it is the only thing a
consumer deciding whether to upgrade can read.

## 0.0.3 — 2026-10-25

A file that names a sibling module's type, function or constant has the `use` line for that module (E2033).  The API tests ship with the package.  No signature changed.

## 0.0.2 — 2026-09-12

### Changed — The README is rewritten in plain technical-writer prose; no signature changed.

## 0.0.1 — 2026-09-11

The **interface**, before anyone implements it.  Every signature, every
type and every effect row is published; every body is `todo()`, and the
release is stamped `NOT IMPLEMENTED — interface only`.  Adding this
package works and calling it panics.

- Seven modules.  `lz4core` is the device decoder and the format's
  constants, `lz4block` the block format for a host, `lz4read` and
  `lz4write` the frame reader and writer, `lz4frame` the descriptor and
  the block size field, `lz4xxh` XXH32, and `lz4error` the fault.
- **The block decoder cannot overrun the caller's buffer.**  An LZ4
  block does not carry its output size, so `lz4core.step` takes the
  room the caller has left and refuses rather than asking for a copy
  that would not fit — and `lz4block.decompress` takes a capacity for
  the same reason.  `Lz4OutputFull` answers false to `is_corrupt`,
  because a small buffer is a sizing decision meeting a good block.
- **`@tier(embedded)` is built, not asserted.**
  `tests/embedded_probe.nv` is a bootloader's decode loop — a page of
  output, a compressed image, one byte in and one action out — and the
  audit's `core-embedded` row compiles it for a Cortex-M4.  `lz4core`
  speaks `Int` and `u8` and carries its whole state in a `@value`
  struct; the modules that speak `Bytes` are separate, because one
  host-only function in a compilation unit is an undefined symbol at
  embedded link time.
- **A block is not a file**, and the README says so first: a bare block
  fed to the frame reader is `Lz4BadMagic` and a frame fed to the block
  decoder decodes its magic as a token.
- **Block independence is a field, not a bit**, with what it costs
  written beside it — and it is the same mechanism as a dictionary, so
  there is no separate dictionary machinery.
- **bitstream-nv is deliberately not a dependency.**  The grid's plan
  expected both compressors to take it; there is no bit stream in LZ4,
  so it would be a dependency every consumer downloads and no function
  uses.  No second bit reader is declared either.
- **XXH32 is a module here, not a dependency**, because no xxhash
  package exists on the registry.  It is prefixed `Lz4` so that it and
  zstd-nv's XXH64 can be in a program together; the lane report asks
  for an `xxhash-nv` row so they can collapse into one.
- `tests/` holds twenty-three API tests across two files, every one
  red, plus the device probe.  The values asserted are read off the two
  format specifications and off XXH32's published vectors; the
  reference corpus becomes a generated run beside them when the bodies
  land.
