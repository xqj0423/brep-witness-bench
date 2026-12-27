"""Frozen public scoring inputs, independent of the candidate and of its manifest."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path
from types import MappingProxyType


class ScoringInputError(ValueError):
    """The scoring input inventory or its bytes do not match the contract."""


_NAME = "step_witness_chamfer.json"
# Release-owned, benchmarks-root-relative POSIX key; never infer a digest from
# the candidate, its case label, the checked-out manifest, or the sidecar.
_FROZEN = MappingProxyType({
    "fillets/C05_asymmetric_chamfer/step_witness_chamfer.json": (
        197,
        "ff85f79ba1ff17b6947429abd1ab861de2df7ff73727b4a5091fda692378315f",
    ),
})


def _linked(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    )


def _directory(path: Path, label: str) -> None:
    info = path.lstat()
    if _linked(info) or not stat.S_ISDIR(info.st_mode):
        raise ScoringInputError(f"scoring_input:unsafe_directory:{label!r}")


def _inventory(base: Path) -> tuple[set[str], bool]:
    found: set[str] = set()
    has_manifest = False
    pending = [base]
    while pending:
        directory = pending.pop()
        _directory(directory, directory.relative_to(base).as_posix())
        # scandir propagates access failures; do not silently drop unreadable branches.
        with os.scandir(directory) as entries:
            for entry in sorted(entries, key=lambda item: item.name):
                path = directory / entry.name
                rel = path.relative_to(base).as_posix()
                info = entry.stat(follow_symlinks=False)
                if _linked(info):
                    raise ScoringInputError(f"scoring_input:link_or_reparse:{rel!r}")
                name = entry.name.rstrip(" .").casefold()
                if directory == base and name == "dataset_manifest.json":
                    has_manifest = True
                if name == _NAME:
                    if not stat.S_ISREG(info.st_mode):
                        raise ScoringInputError(f"scoring_input:not_regular:{rel!r}")
                    # Preserve original spelling: aliases never match the frozen key.
                    found.add(rel)
                elif stat.S_ISDIR(info.st_mode):
                    pending.append(path)
    return found, has_manifest


def _verified_bytes(base: Path, rel: str, size: int, digest: str) -> bytes:
    path = base.joinpath(*rel.split("/"))
    parent = base
    _directory(parent, ".")
    for name in rel.split("/")[:-1]:
        parent = parent / name
        _directory(parent, parent.relative_to(base).as_posix())
    if path.resolve(strict=True) != path:
        raise ScoringInputError(f"scoring_input:redirect:{rel!r}")
    before = path.lstat()
    if _linked(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink > 1:
        raise ScoringInputError(f"scoring_input:not_plain_file:{rel!r}")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (
            _linked(opened) or not stat.S_ISREG(opened.st_mode)
            or opened.st_nlink > 1 or not os.path.samestat(before, opened)
        ):
            raise ScoringInputError(f"scoring_input:changed_during_open:{rel!r}")
        raw = stream.read(2 * size + 1)  # bounded even if the input is replaced
        after = path.lstat()
        if _linked(after) or after.st_nlink > 1 or not os.path.samestat(opened, after):
            raise ScoringInputError(f"scoring_input:changed_during_read:{rel!r}")

    # Normalize a *uniform* CRLF checkout, not arbitrary whitespace or JSON.
    if b"\r" in raw:
        remainder = raw.replace(b"\r\n", b"")
        if b"\r" in remainder or b"\n" in remainder:
            raise ScoringInputError(f"scoring_input:mixed_or_bare_cr:{rel!r}")
        raw = raw.replace(b"\r\n", b"\n")
    if raw.startswith(b"\xef\xbb\xbf") or not raw.endswith(b"\n"):
        raise ScoringInputError(f"scoring_input:bom_or_missing_final_lf:{rel!r}")
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
        raise ScoringInputError(f"scoring_input:frozen_bytes_mismatch:{rel!r}")
    return raw


def verify_scoring_sidecars(root: Path | str, *, strict: bool = True) -> dict[str, bytes]:
    """Return verified LF bytes. Do not reopen the path when translating specifications.

    Public callers request strict mode even for a damaged copy. Explicit generic mode
    supports plain sidecar-free subsets only, and cannot downgrade a manifest root.
    """
    try:
        base = Path(root).absolute()
        _directory(base, ".")
        base = base.resolve(strict=True)
        found, has_manifest = _inventory(base)
        if not strict and has_manifest:
            raise ScoringInputError("scoring_input:manifest_root_requires_public_verification")
        expected = set(_FROZEN) if strict else set()
        if found != expected:
            raise ScoringInputError(
                f"scoring_input:inventory:missing={sorted(expected - found)!r};"
                f"unbound={sorted(found - expected)!r}"
            )
        return {rel: _verified_bytes(base, rel, *_FROZEN[rel]) for rel in sorted(expected)}
    except (OSError, RuntimeError) as exc:
        # A disappearing path, access failure or symlink loop is an integrity
        # error, not a sidecar-free fixture. Do not expose absolute path names.
        raise ScoringInputError(f"scoring_input:unreadable:{type(exc).__name__}") from exc
