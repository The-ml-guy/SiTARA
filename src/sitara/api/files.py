from datetime import datetime, timezone
import os
from pathlib import Path, PureWindowsPath
import stat
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from sitara.tools.file_tools import FileTools

router = APIRouter(prefix="/api/files", tags=["files"])


def _get_downloads_root() -> Path:
    folder = Path(FileTools.get_downloads_dir())
    if not folder.is_dir() or _linked(folder):
        raise HTTPException(503, "Downloads is unavailable")
    return folder.resolve()


def _linked(path: Path) -> bool:
    info = path.lstat()
    return bool(
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (stat.S_ISREG(info.st_mode) and info.st_nlink > 1)
    )


def _resolve_under_downloads(rel_path: str = "") -> Path:
    root = _get_downloads_root()
    target = root
    if not rel_path:
        return root
    for part in rel_path.replace("\\", "/").split("/"):
        if (not part or part.endswith((" ", ".")) or ":" in part or "\x00" in part
                or (os.path.isreserved(part) if hasattr(os.path, "isreserved")
                    else PureWindowsPath(part).is_reserved())):
            raise HTTPException(403, "Invalid Downloads path")
        target = target / part
        try:
            if _linked(target):
                raise HTTPException(403, "Links are not shared")
        except OSError:
            raise HTTPException(404, "Entry unavailable")
    target = target.resolve()
    if target != root and not target.is_relative_to(root):
        raise HTTPException(status_code=403, detail="Access denied: path outside Downloads")
    return target


@router.get("/downloads")
def list_downloads(
    subpath: str = Query(default="", description="Relative subdirectory inside Downloads"),
    q: str = Query(default="", description="Optional filename filter"),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> Dict[str, Any]:
    """Lists files and folders in the Windows Downloads directory (protected by BearerAuth for Tailscale)."""
    root = _get_downloads_root()
    target = _resolve_under_downloads(subpath)
    if not target.exists() or not target.is_dir():
        raise HTTPException(status_code=404, detail="Directory not found in Downloads")

    query_lower = q.strip().lower()
    entries: List[Dict[str, Any]] = []
    for item in target.iterdir():
        if query_lower and query_lower not in item.name.lower():
            continue
        try:
            if _linked(item) or not (item.is_dir() or item.is_file()):
                continue
            stat = item.stat()
            rel = item.resolve().relative_to(root).as_posix()
            entries.append({
                "name": item.name,
                "relative_path": rel,
                "is_dir": item.is_dir(),
                "size_bytes": 0 if item.is_dir() else stat.st_size,
                "modified_ts": stat.st_mtime,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            })
        except (OSError, ValueError):
            continue

    entries.sort(key=lambda e: (not e["is_dir"], -e["modified_ts"], e["name"].casefold()))
    return {
        "status": "success",
        "root": str(root),
        "subpath": "" if target == root else target.relative_to(root).as_posix(),
        "entries": entries[offset:offset+limit],
        "total": len(entries),
    }


@router.get("/downloads/download")
def download_from_downloads(
    path: str = Query(..., description="Relative file path inside Downloads"),
) -> FileResponse:
    """Streams a file from the Windows Downloads directory (protected by BearerAuth for Tailscale)."""
    target = _resolve_under_downloads(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found in Downloads")
    return FileResponse(path=str(target), filename=target.name)
