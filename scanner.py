from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable


SUPPORTED_ARCHIVE_SUFFIXES = {".zip", ".7z", ".rar"}
MULTIPART_RAR_PART_RE = re.compile(r"(?i)\.part0*1\.rar$")
MULTIPART_NUMERIC_RE = re.compile(r"(?i)(\.7z|\.zip)\.001$")
MULTIPART_RAR_OLD_SPLIT_RE = re.compile(r"(?i)\.r\d\d$")
MULTIPART_RAR_PART_ANY_RE = re.compile(r"(?i)(.*\.part)0*(\d+)\.rar$")
MULTIPART_NUMERIC_ANY_RE = re.compile(r"(?i)(.*(?:\.7z|\.zip)\.)(\d+)$")


@dataclass(slots=True)
class ArchiveItem:
    path: Path
    display_name: str
    kind: str


def normalize_suffixes(suffixes: list[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for suffix in suffixes:
        value = str(suffix).strip().lower()
        if not value:
            continue
        if not value.startswith("."):
            value = f".{value}"
        if value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    return normalized


def is_disguised_candidate(entry: Path, disguised_suffixes: Iterable[str] | None = None) -> bool:
    disguised_suffix_set = set(normalize_suffixes(list(disguised_suffixes or [])))
    return bool(disguised_suffix_set) and entry.suffix.lower() in disguised_suffix_set


def is_supported_archive(entry: Path) -> bool:
    name = entry.name.lower()
    suffix = entry.suffix.lower()

    if MULTIPART_NUMERIC_RE.search(name):
        return True
    if MULTIPART_RAR_PART_RE.search(name):
        return True
    if MULTIPART_RAR_OLD_SPLIT_RE.search(name):
        return False
    if suffix in SUPPORTED_ARCHIVE_SUFFIXES:
        return True
    return False


def archive_kind(entry: Path) -> str:
    name = entry.name.lower()
    if MULTIPART_NUMERIC_RE.search(name) or MULTIPART_RAR_PART_RE.search(name):
        return "multipart_archive"
    return "archive"


def classify_archive_entry(entry: Path, disguised_suffixes: Iterable[str] | None = None) -> str | None:
    if is_supported_archive(entry):
        return archive_kind(entry)
    if is_disguised_candidate(entry, disguised_suffixes):
        return "disguised_candidate"
    return None


def iter_related_archive_parts(entry: Path) -> list[Path]:
    name = entry.name
    parent = entry.parent

    numeric_match = MULTIPART_NUMERIC_ANY_RE.match(name)
    if numeric_match:
        prefix, _number = numeric_match.groups()
        related: list[Path] = []
        for child in parent.iterdir():
            if not child.is_file():
                continue
            child_match = MULTIPART_NUMERIC_ANY_RE.match(child.name)
            if child_match and child_match.group(1).lower() == prefix.lower():
                related.append(child)
        return sorted(related, key=lambda item: item.name.lower())

    rar_part_match = MULTIPART_RAR_PART_ANY_RE.match(name)
    if rar_part_match:
        prefix, _number = rar_part_match.groups()
        related: list[Path] = []
        for child in parent.iterdir():
            if not child.is_file():
                continue
            child_match = MULTIPART_RAR_PART_ANY_RE.match(child.name)
            if child_match and child_match.group(1).lower() == prefix.lower():
                related.append(child)
        return sorted(related, key=lambda item: item.name.lower())

    if entry.suffix.lower() == ".rar":
        stem = entry.stem
        related = [entry]
        related.extend(
            child
            for child in parent.iterdir()
            if child.is_file() and child.stem.lower() == stem.lower() and MULTIPART_RAR_OLD_SPLIT_RE.search(child.name.lower())
        )
        return sorted({path for path in related}, key=lambda item: item.name.lower())

    return [entry]


def scan_archives(directory: str, include_disguised: bool = True, disguised_suffixes: list[str] | None = None) -> list[ArchiveItem]:
    base_path = Path(directory)
    if not base_path.exists() or not base_path.is_dir():
        return []

    disguised_suffix_set = set(normalize_suffixes(disguised_suffixes or []))
    items: list[ArchiveItem] = []
    for entry in sorted(base_path.iterdir(), key=lambda item: item.name.lower()):
        if not entry.is_file():
            continue


        kind = classify_archive_entry(entry, disguised_suffix_set if include_disguised else [])
        if kind:
            items.append(ArchiveItem(path=entry, display_name=entry.name, kind=kind))

    return items
