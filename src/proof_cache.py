"""Store the prover's result on disk, so that only the first run has to wait.

The file name is a hash of the laws and of the prover's source, so a change to
either starts over. The contents carry a checksum: a damaged file is replaced
rather than read as proofs that nobody found.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import zlib
from collections.abc import Sequence
from pathlib import Path
from typing import Final

import numpy as np

import completion
import term
from completion import provable_implications
from term import Term

logger = logging.getLogger(__name__)

_SOURCES: tuple[Path, ...] = (Path(completion.__file__), Path(term.__file__))
# Shorter lists are proven faster than they are worth storing.
_CACHE_FROM: Final = 200
_DIGEST_BYTES: Final = 32


def _default_directory() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return Path(base) / "math-cheatsheet"


def _key(laws: Sequence[tuple[Term, Term]]) -> bytes:
    digest = hashlib.sha256()
    for source in _SOURCES:
        digest.update(hashlib.sha256(source.read_bytes()).digest())
    for lhs, rhs in laws:
        digest.update(f"{lhs} = {rhs}\n".encode())
    return digest.digest()


def _read(path: Path, key: bytes, count: int) -> np.ndarray | None:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        logger.warning("Cannot read the stored proofs in %s: %s", path, exc)
        return None
    checksum, packed = data[:_DIGEST_BYTES], data[_DIGEST_BYTES:]
    if hashlib.sha256(key + packed).digest() != checksum:
        logger.warning("The stored proofs in %s are damaged; proving again", path)
        return None
    bits = np.frombuffer(zlib.decompress(packed), dtype=np.uint8)
    return np.unpackbits(bits, count=count * count).reshape(count, count).astype(bool)


def _write(path: Path, key: bytes, proven: np.ndarray) -> None:
    packed = zlib.compress(np.packbits(proven).tobytes())
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written aside and renamed, so no reader sees half a file.
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            try:
                file.write(hashlib.sha256(key + packed).digest() + packed)
                file.close()
                os.replace(file.name, path)
            except OSError:
                os.unlink(file.name)
                raise
    except OSError as exc:
        logger.warning("Cannot store the proofs in %s: %s", path, exc)


def load_or_prove(laws: Sequence[tuple[Term, Term]], directory: Path | None = None) -> np.ndarray:
    """:func:`completion.provable_implications`, remembered between runs.

    ``directory`` defaults to ``math-cheatsheet`` in the user's cache directory.
    """
    if len(laws) < _CACHE_FROM:
        return provable_implications(laws)
    key = _key(laws)
    path = (directory or _default_directory()) / f"proofs-{key.hex()}"
    proven = _read(path, key, len(laws))
    if proven is None:
        proven = provable_implications(laws)
        _write(path, key, proven)
    return proven
