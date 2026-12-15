"""BLAKE3 hashing: optional fast binding if the `blake3` package is present,
otherwise a self-contained pure-Python implementation of the BLAKE3 spec.

The stored digests are BLAKE3 either way (verified against the reference
package and official test vectors in tests/test_blake3_vectors.py).
Pure-Python is slower; it exists so the trust/resume logic never depends
on network installs at runtime. The future Rust core will use the
`blake3` crate behind this same interface (plan SUP-6 context).
"""
from __future__ import annotations

import struct

try:  # pragma: no cover - exercised only when the wheel is installed
    from blake3 import blake3 as _fast_blake3

    def blake3_hex(data: bytes) -> str:
        return _fast_blake3(data).hexdigest()

    def blake3_file(path, segment_size: int | None = None):
        h = _fast_blake3()
        segs = []
        with open(path, "rb") as f:
            while True:
                seg = f.read(segment_size) if segment_size else f.read(1 << 20)
                if not seg:
                    break
                if segment_size:
                    segs.append(_fast_blake3(seg).hexdigest())
                h.update(seg)
        return h.hexdigest(), segs

    _FAST = True
except Exception:  # ImportError and friends: fall through to pure Python
    _FAST = False

_MASK = 0xFFFFFFFF
_IV = [0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A,
       0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19]
_MSG_PERMUTATION = [2, 6, 3, 10, 7, 0, 4, 13, 1, 11, 12, 5, 9, 14, 15, 8]
_CHUNK_START = 1
_CHUNK_END = 2
_PARENT = 4
_ROOT = 8
_BLOCK_LEN = 64
_CHUNK_LEN = 1024


def _rotr(x: int, n: int) -> int:
    return ((x >> n) | (x << (32 - n))) & _MASK


def _g(state, a, b, c, d, mx, my):
    state[a] = (state[a] + state[b] + mx) & _MASK
    state[d] = _rotr(state[d] ^ state[a], 16)
    state[c] = (state[c] + state[d]) & _MASK
    state[b] = _rotr(state[b] ^ state[c], 12)
    state[a] = (state[a] + state[b] + my) & _MASK
    state[d] = _rotr(state[d] ^ state[a], 8)
    state[c] = (state[c] + state[d]) & _MASK
    state[b] = _rotr(state[b] ^ state[c], 7)


def _round_fn(state, m):
    _g(state, 0, 4, 8, 12, m[0], m[1])
    _g(state, 1, 5, 9, 13, m[2], m[3])
    _g(state, 2, 6, 10, 14, m[4], m[5])
    _g(state, 3, 7, 11, 15, m[6], m[7])
    _g(state, 0, 5, 10, 15, m[8], m[9])
    _g(state, 1, 6, 11, 12, m[10], m[11])
    _g(state, 2, 7, 8, 13, m[12], m[13])
    _g(state, 3, 4, 9, 14, m[14], m[15])
    return state


def _permute(m):
    return [m[i] for i in _MSG_PERMUTATION]


def _compress(cv, block_words, counter, block_len, flags):
    state = (list(cv) + _IV[:4] +
             [counter & _MASK, (counter >> 32) & _MASK, block_len, flags])
    m = list(block_words)
    for r in range(7):
        _round_fn(state, m)
        if r != 6:
            m = _permute(m)
    out = [0] * 16
    for i in range(8):
        out[i] = state[i] ^ state[i + 8]
        out[i + 8] = state[i + 8] ^ cv[i]
    return out


def _words_from_block(block: bytes):
    block = block + b"\x00" * (64 - len(block))
    return list(struct.unpack("<16I", block[:64]))


def _serialize_words(words) -> bytes:
    return struct.pack("<16I", *words)


class _Output:
    __slots__ = ("cv_words", "block_words", "counter", "block_len", "flags")

    def __init__(self, cv_words, block_words, counter, block_len, flags):
        self.cv_words = cv_words
        self.block_words = block_words
        self.counter = counter
        self.block_len = block_len
        self.flags = flags

    def chaining_value(self):
        return _compress(self.cv_words, self.block_words, self.counter,
                         self.block_len, self.flags)[:8]

    def root_bytes(self, n: int) -> bytes:
        out = _compress(self.cv_words, self.block_words, self.counter,
                        self.block_len, self.flags | _ROOT)
        return _serialize_words(out)[:n]


def _parent_output(left_cv, right_cv) -> _Output:
    return _Output(_IV[:], list(left_cv) + list(right_cv), 0, 64, _PARENT)


def _parent_cv(left_cv, right_cv):
    return _parent_output(left_cv, right_cv).chaining_value()


class _ChunkState:
    __slots__ = ("cv", "chunk_counter", "buf", "blocks_compressed")

    def __init__(self, chunk_counter: int):
        self.cv = _IV[:]
        self.chunk_counter = chunk_counter
        self.buf = b""
        self.blocks_compressed = 0

    def __len__(self):
        return self.blocks_compressed * 64 + len(self.buf)

    def _start_flag(self):
        return _CHUNK_START if self.blocks_compressed == 0 else 0

    def update(self, data: bytes):
        while data:
            if len(self.buf) == 64:
                self.cv = _compress(
                    self.cv, _words_from_block(self.buf), self.chunk_counter,
                    64, self._start_flag())[:8]
                self.blocks_compressed += 1
                self.buf = b""
            take = min(64 - len(self.buf), len(data))
            self.buf += data[:take]
            data = data[take:]

    def output(self) -> _Output:
        return _Output(self.cv, _words_from_block(self.buf),
                       self.chunk_counter, len(self.buf),
                       self._start_flag() | _CHUNK_END)


class _PureBlake3:
    """Streaming BLAKE3 hasher (reference algorithm with a CV stack)."""

    def __init__(self):
        self._chunk = _ChunkState(0)
        self._cv_stack: list = []

    def update(self, data: bytes):
        while data:
            if len(self._chunk) == _CHUNK_LEN:
                cv = self._chunk.output().chaining_value()
                total_chunks = self._chunk.chunk_counter + 1
                while total_chunks % 2 == 0:
                    cv = _parent_cv(self._cv_stack.pop(), cv)
                    total_chunks //= 2
                self._cv_stack.append(cv)
                self._chunk = _ChunkState(self._chunk.chunk_counter + 1)
            take = min(_CHUNK_LEN - len(self._chunk), len(data))
            self._chunk.update(data[:take])
            data = data[take:]
        return self

    def digest(self) -> bytes:
        output = self._chunk.output()
        stack = list(self._cv_stack)
        while stack:
            output = _parent_output(stack.pop(), output.chaining_value())
        return output.root_bytes(32)

    def hexdigest(self) -> str:
        return self.digest().hex()


if not _FAST:

    def blake3_hex(data: bytes) -> str:
        h = _PureBlake3()
        h.update(data)
        return h.hexdigest()

    def blake3_file(path, segment_size: int | None = None):
        """Return (whole_file_hex, [segment_hex...] or []) streaming from disk."""
        h = _PureBlake3()
        segs = []
        with open(path, "rb") as f:
            if segment_size:
                while True:
                    seg = f.read(segment_size)
                    if not seg:
                        break
                    segs.append(blake3_hex(seg))
                    h.update(seg)
            else:
                while True:
                    seg = f.read(1 << 20)
                    if not seg:
                        break
                    h.update(seg)
        return h.hexdigest(), segs
