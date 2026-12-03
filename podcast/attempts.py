"""Numbered attempts per step, so re-running a step never overwrites an earlier result.

data/<episode>/ holds script.1.txt, script.2.txt, ... (and script.N.rejected.txt), and
episode.1.mp3, episode.2.mp3, ... Each attempt carries its sources as a .json sidecar
(script.2.json, episode.1.json), so the show notes always match the audio they go with.
The next step reads the latest attempt. Folders from before this change have unnumbered
script.txt / episode.mp3 / sources.json; those still count as the latest when nothing is
numbered yet.
"""

from __future__ import annotations

import re
from pathlib import Path


def _numbers(folder: Path, stem: str, rejected: bool) -> list[int]:
    pat = re.compile(rf"{re.escape(stem)}\.(\d+)(\.rejected)?\.\w+")
    out = []
    for p in folder.glob(f"{stem}.*"):
        m = pat.fullmatch(p.name)
        if m and (rejected or not m.group(2)):
            out.append(int(m.group(1)))
    return out


def next_path(folder: Path, stem: str, ext: str) -> Path:
    """Path for a new attempt, numbered after every earlier one (rejected ones included)."""
    return folder / f"{stem}.{max(_numbers(folder, stem, rejected=True), default=0) + 1}.{ext}"


def rejected_path(path: Path) -> Path:
    """script.3.txt -> script.3.rejected.txt"""
    return path.with_name(f"{path.stem}.rejected{path.suffix}")


def latest(folder: Path, stem: str, ext: str) -> Path | None:
    """The newest good attempt, or the old unnumbered file, or None."""
    nums = [
        n for n in _numbers(folder, stem, rejected=False) if (folder / f"{stem}.{n}.{ext}").exists()
    ]
    if nums:
        return folder / f"{stem}.{max(nums)}.{ext}"
    legacy = folder / f"{stem}.{ext}"
    return legacy if legacy.exists() else None


def sources_for(path: Path) -> Path:
    """The sources sidecar of an attempt (script.2.txt -> script.2.json), else sources.json."""
    side = path.with_suffix(".json")
    return side if side.exists() else path.parent / "sources.json"
