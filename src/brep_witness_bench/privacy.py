"""Privacy and metadata sanitization/auditing for CAD benchmark artifacts.

Covers STEP, JSON, MD, TXT, HTML, binary SLDPRT/SLDASM (raw + zlib streams,
explicitly distinguishing blocking local leaks from upstream factory template paths),
PNG metadata/chunks (EXIF/tEXt/iTXt/zTXt), and built wheel/ZIP archives.
"""

from __future__ import annotations

import os
import re
import struct
import tarfile
import zipfile
import zlib
from pathlib import Path
from typing import Any

from PIL import Image


def sanitize_step_header(step_path: Path) -> dict[str, str]:
    """Rewrite STEP FILE_NAME to bare filename with blank author/organization."""
    raw = step_path.read_text(encoding="latin-1", errors="ignore")
    m = re.search(r"FILE_NAME\s*\(([\s\S]*?)\)\s*;", raw[:4096])
    schema_m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", raw[:4096], re.I)
    schema = schema_m.group(1) if schema_m else "unknown"
    rebuilt = ""
    if m:
        inner = m.group(1)
        args: list[str] = []
        buf: list[str] = []
        depth = 0
        in_str = False
        for ch in inner:
            if ch == "'":
                in_str = not in_str
                buf.append(ch)
            elif not in_str and ch == "(":
                depth += 1
                buf.append(ch)
            elif not in_str and ch == ")":
                depth -= 1
                buf.append(ch)
            elif not in_str and depth == 0 and ch == ",":
                args.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
        args.append("".join(buf).strip())
        if len(args) >= 4:
            args[0] = f"'{step_path.name}'"
            args[2] = "('')"
            args[3] = "('')"
            rebuilt = "FILE_NAME(" + ", ".join(args) + ");"
            raw = raw[: m.start()] + rebuilt + raw[m.end() :]
            step_path.write_text(raw, encoding="latin-1")
    return {"schema": schema, "file_name_line": rebuilt}


def _scan_text_for_secrets(text: str) -> list[str]:
    lower = text.lower()
    user = os.environ.get("USERNAME", "")
    comp = os.environ.get("COMPUTERNAME", "")
    hits: list[str] = []
    if comp and comp.lower() in lower:
        hits.append("COMPUTERNAME")
    if re.search(r"[a-z]:[\\/]users[\\/][^\s\"'<>|]+", lower):
        hits.append("LOCAL_USER_PATH")
    if re.search(r"[\\/]one" + r"drive[\\/]", lower):
        hits.append("ONEDRIVE")
    if user:
        if len(user) <= 4:
            if re.search(rf"(?<![a-z0-9_]){re.escape(user.lower())}(?![a-z0-9_])", lower):
                hits.append("USERNAME")
        elif user.lower() in lower:
            hits.append("USERNAME")
    if re.search(r"[a-zA-Z0-9._%+-]+@(?!example\.com)[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text):
        hits.append("EMAIL")
    # Common API key/token patterns
    if re.search(r"\b(ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,})\b", text):
        hits.append("SECRET_TOKEN")
    return sorted(set(hits))


def _extract_zlib_streams(data: bytes) -> list[tuple[str, bytes]]:
    """Scan binary OLE/SLDPRT container for raw + zlib-compressed payloads."""
    streams: list[tuple[str, bytes]] = [("raw", data)]
    for header in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
        start = 0
        idx = 0
        while True:
            pos = data.find(header, start)
            if pos < 0:
                break
            try:
                dec = zlib.decompress(data[pos:])
                if len(dec) >= 32:
                    streams.append((f"zlib@{pos}", dec))
            except Exception:
                pass
            start = pos + 2
            idx += 1
            if idx > 200:
                break
    return streams


def audit_binary_cad_privacy(path: Path) -> dict[str, Any]:
    """Check binary CAD files (SLDPRT) for local username, computername, user paths, emails, and factory template paths."""
    user = os.environ.get("USERNAME", "")
    comp = os.environ.get("COMPUTERNAME", "")
    user_l = user.lower()
    comp_l = comp.lower()

    data = path.read_bytes()
    streams = _extract_zlib_streams(data)

    local_user_paths: set[str] = set()
    factory_other_paths: set[str] = set()
    comp_hits: set[str] = set()
    email_hits: set[str] = set()
    username_token_hits: set[str] = set()

    for label, payload in streams:
        for text in (
            payload.decode("latin-1", errors="ignore"),
            payload.decode("utf-16le", errors="ignore"),
            payload[1:].decode("utf-16le", errors="ignore"),
        ):
            for m in re.finditer(r"[A-Za-z]:\\Users\\([^\\\x00\"<>|\r\n]{1,40})", text, re.I):
                u = m.group(1)
                if user_l and u.lower() == user_l:
                    local_user_paths.add(label)
                else:
                    factory_other_paths.add(f"{label}:{u}")
            if comp_l and comp_l in text.lower():
                comp_hits.add(label)
            if user_l and len(user_l) >= 3:
                if re.search(rf"(?<![A-Za-z0-9_]){re.escape(user_l)}(?![A-Za-z0-9_])", text.lower()):
                    if any(k in text.lower() for k in ("users\\", "author", "saved", "c:\\", "d:\\")):
                        username_token_hits.add(label)
            for em in re.finditer(
                r"[A-Za-z0-9._%+-]+@(?!example\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text
            ):
                email_hits.add(f"{label}:{em.group(0)}")

    clean = not (local_user_paths or comp_hits or email_hits or username_token_hits)
    return {
        "file": str(path),
        "kind": "binary_cad",
        "clean": clean,
        "local_user_path_hits": sorted(local_user_paths),
        "computername_hits": sorted(comp_hits),
        "email_hits": sorted(email_hits),
        "username_context_hits": sorted(username_token_hits),
        "factory_template_paths": sorted(factory_other_paths),
    }


def audit_png_privacy(path: Path) -> dict[str, Any]:
    """Inspect PNG EXIF/info dictionary AND raw PNG tEXt/iTXt/zTXt chunks for sensitive metadata."""
    chunks_text: list[str] = []
    info_keys: list[str] = []
    with Image.open(path) as im:
        for k, v in (im.info or {}).items():
            info_keys.append(str(k))
            if isinstance(v, bytes):
                chunks_text.append(v.decode("latin-1", errors="ignore"))
            else:
                chunks_text.append(f"{k}={v}")

    raw = path.read_bytes()
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        pos = 8
        while pos + 8 <= len(raw):
            length = struct.unpack(">I", raw[pos : pos + 4])[0]
            ctype = raw[pos + 4 : pos + 8]
            cdata = raw[pos + 8 : pos + 8 + length]
            pos += 12 + length
            if ctype in (b"tEXt", b"iTXt"):
                chunks_text.append(cdata.decode("utf-8", errors="ignore"))
            elif ctype == b"zTXt":
                nul = cdata.find(b"\x00")
                if nul >= 0 and nul + 2 < len(cdata):
                    try:
                        dec = zlib.decompress(cdata[nul + 2 :])
                        chunks_text.append(dec.decode("utf-8", errors="ignore"))
                    except Exception:
                        pass
            if ctype == b"IEND":
                break

    combined = "\n".join(chunks_text)
    hits = _scan_text_for_secrets(combined)
    return {
        "file": str(path),
        "kind": "png",
        "clean": len(hits) == 0,
        "hits": hits,
        "metadata_keys": sorted(set(info_keys)),
    }


def audit_text_privacy(path: Path) -> dict[str, Any]:
    """Check text files (STEP, JSON, MD, TXT, HTML, PY) for sensitive personal metadata."""
    text = path.read_text(encoding="utf-8", errors="replace")
    hits = _scan_text_for_secrets(text)
    return {"file": str(path), "kind": "text", "clean": len(hits) == 0, "hits": hits}


def _scan_png_bytes(raw: bytes) -> tuple[list[str], list[str]]:
    """Scan PNG raw bytes for tEXt/iTXt/zTXt chunk leaks."""
    chunks_text: list[str] = []
    chunk_types: list[str] = []
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        pos = 8
        while pos + 8 <= len(raw):
            length = struct.unpack(">I", raw[pos : pos + 4])[0]
            ctype = raw[pos + 4 : pos + 8]
            cdata = raw[pos + 8 : pos + 8 + length]
            pos += 12 + length
            chunk_types.append(ctype.decode("latin-1", errors="ignore"))
            if ctype in (b"tEXt", b"iTXt"):
                chunks_text.append(cdata.decode("utf-8", errors="ignore"))
            elif ctype == b"zTXt":
                nul = cdata.find(b"\x00")
                if nul >= 0 and nul + 2 < len(cdata):
                    try:
                        dec = zlib.decompress(cdata[nul + 2 :])
                        chunks_text.append(dec.decode("utf-8", errors="ignore"))
                    except Exception:
                        pass
            if ctype == b"IEND":
                break
    return _scan_text_for_secrets("\n".join(chunks_text)), sorted(set(chunk_types))


def audit_archive_privacy(archive_path: Path, display_name: str | None = None) -> dict[str, Any]:
    """Audit all text, metadata, and PNG entries inside a wheel (.whl), ZIP (.zip), or sdist (.tar.gz) archive."""
    if not archive_path.is_file():
        return {
            "archive": display_name or archive_path.name,
            "clean": False,
            "error": "archive_not_found",
            "total_members": 0,
            "text_members_scanned": 0,
            "png_members_scanned": 0,
            "unscanned_binary_count": 0,
            "flagged_count": 1,
            "flagged": [{"member": str(archive_path.name), "hits": ["ARCHIVE_NOT_FOUND"]}],
        }
    text_exts = {".py", ".txt", ".md", ".json", ".toml", ".cfg", ".html", ".step", ".stp", ".yml", ".yaml", ""}
    meta_suffixes = ("METADATA", "WHEEL", "RECORD", "LICENSE", "LICENSE-DATA", "PKG-INFO", "ENTRY_POINTS.TXT")
    total_members = 0
    text_scanned = 0
    png_scanned = 0
    unscanned_binary: list[str] = []
    flagged: list[dict[str, Any]] = []

    def _inspect_member(name: str, raw: bytes) -> None:
        nonlocal total_members, text_scanned, png_scanned
        total_members += 1
        ext = Path(name).suffix.lower()
        if ext == ".png":
            png_scanned += 1
            hits, _ = _scan_png_bytes(raw)
            if hits:
                flagged.append({"member": name, "hits": hits})
        elif ext in text_exts or name.upper().endswith(meta_suffixes):
            text_scanned += 1
            txt = raw.decode("utf-8", errors="replace")
            hits = _scan_text_for_secrets(txt)
            if hits:
                flagged.append({"member": name, "hits": hits})
        else:
            unscanned_binary.append(name)

    lower_name = archive_path.name.lower()
    if lower_name.endswith((".tar.gz", ".tgz")):
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                fobj = tf.extractfile(member)
                if fobj is None:
                    continue
                _inspect_member(member.name, fobj.read())
    else:
        with zipfile.ZipFile(archive_path, "r") as zf:
            for name in zf.namelist():
                if name.endswith("/"):
                    continue
                _inspect_member(name, zf.read(name))

    if unscanned_binary:
        flagged.append({"member": f"{len(unscanned_binary)}_binary_members", "hits": ["UNSCANNED_BINARY_IN_ARCHIVE"]})
    return {
        "archive": display_name or archive_path.name,
        "total_members": total_members,
        "text_members_scanned": text_scanned,
        "png_members_scanned": png_scanned,
        "unscanned_binary_count": len(unscanned_binary),
        "flagged_count": len(flagged),
        "clean": len(flagged) == 0,
        "flagged": flagged,
    }


def audit_directory_privacy(
    root: Path, include_png: bool = True, display_root: str | None = None
) -> dict[str, Any]:
    """Audit all deliverable files (text, HTML, PNG metadata, binary CAD) under a directory."""
    if not root.is_dir():
        return {
            "root": display_root or str(root),
            "files_scanned": 0,
            "counts_by_kind": {"text": 0, "binary_cad": 0, "png": 0},
            "flagged_count": 1,
            "clean": False,
            "error": "directory_not_found",
            "flagged": [{"file": display_root or str(root), "hits": ["DIRECTORY_NOT_FOUND"]}],
            "sldprt_factory_template_notice_count": 0,
            "sldprt_factory_template_files": [],
        }

    text_exts = {".step", ".stp", ".json", ".md", ".txt", ".html", ".toml", ".py", ".yml", ".yaml"}
    bin_exts = {".sldprt", ".sldasm"}
    results: list[dict[str, Any]] = []
    flagged: list[dict[str, Any]] = []
    factory_template_files: list[dict[str, Any]] = []
    counts_by_kind: dict[str, int] = {"text": 0, "binary_cad": 0, "png": 0}

    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if any(part in (".venv", "__pycache__", ".pytest_cache", ".ruff_cache") for part in p.parts):
            continue
        ext = p.suffix.lower()
        rel_str = str(p.relative_to(root)).replace("\\", "/")
        if ext in text_exts:
            r = audit_text_privacy(p)
            r["file"] = rel_str
            counts_by_kind["text"] += 1
        elif ext in bin_exts:
            r = audit_binary_cad_privacy(p)
            r["file"] = rel_str
            counts_by_kind["binary_cad"] += 1
            if r.get("factory_template_paths"):
                factory_template_files.append(
                    {"file": rel_str, "factory_template_paths": r["factory_template_paths"]}
                )
        elif include_png and ext == ".png":
            r = audit_png_privacy(p)
            r["file"] = rel_str
            counts_by_kind["png"] += 1
        else:
            continue
        results.append(r)
        if not r["clean"]:
            flagged.append(r)

    return {
        "root": display_root or root.name,
        "files_scanned": len(results),
        "counts_by_kind": counts_by_kind,
        "flagged_count": len(flagged),
        "clean": len(flagged) == 0,
        "flagged": flagged,
        "sldprt_factory_template_notice_count": len(factory_template_files),
        "sldprt_factory_template_files": factory_template_files[:10],
    }
