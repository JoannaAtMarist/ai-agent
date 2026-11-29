"""Read-only stdio MCP server for saved garden plans.

The process serves only list_saved_garden_plans and read_saved_garden_plan.
Both tools stay inside the garden-plans directory. They do not follow symlinks,
accept nested paths, or write files.
"""
from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

MAX_PLAN_BYTES = 65_536
_PLAN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.json$")
_READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

mcp = FastMCP("garden-plans", log_level="ERROR")


def _err(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": code, "message": message}


def _valid_id(plan_id: object) -> bool:
    return isinstance(plan_id, str) and _PLAN_ID.fullmatch(plan_id) is not None


def _configured_root() -> tuple[Path | None, dict[str, Any] | None]:
    raw = os.environ.get("GARDEN_PLANS_DIR", "").strip()
    path = Path(raw) if raw else Path(__file__).resolve().parent.parent / "data" / "garden_plans"
    try:
        root = path.resolve(strict=True)
    except OSError:
        return None, _err("plans_directory_unavailable", "The garden plans directory is not available.")
    if not root.is_dir():
        return None, _err("plans_directory_unavailable", "The garden plans directory is not available.")
    try:
        info = os.lstat(root)
    except OSError:
        return None, _err("plans_directory_unavailable", "The garden plans directory is not available.")
    if _is_reparse(info) or not stat.S_ISDIR(info.st_mode):
        return None, _err("plans_directory_unavailable", "The garden plans directory is not available.")
    return root, None


def _is_reparse(info: os.stat_result) -> bool:
    """True for a symlink or another reparse point. Does not follow the link."""
    if stat.S_ISLNK(info.st_mode):
        return True
    attributes = getattr(info, "st_file_attributes", 0) or 0
    return bool(attributes & 0x400)


def _use_dir_fd() -> bool:
    """Directory descriptors and O_NOFOLLOW are POSIX. Windows needs the other reader."""
    return os.name == "posix" and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY")


def _windows_attributes_rejected(attributes: int) -> bool:
    """Reject directories and reparse points opened without following them."""
    file_attribute_reparse_point = 0x400
    file_attribute_directory = 0x10
    return bool(attributes & (file_attribute_reparse_point | file_attribute_directory))


def _strip_extended_path(text: str) -> str:
    if text.startswith("\\\\?\\UNC\\"):
        return "\\\\" + text[8:]
    if text.startswith("\\\\?\\"):
        return text[4:]
    return text


def _final_path_is_child(root: Path, name: str, final: str | None) -> bool:
    """True only when the opened path is exactly root/name. Backslashes are compared as-is."""
    if not isinstance(final, str) or not _valid_id(name):
        return False
    text = os.path.normcase(_strip_extended_path(final)).replace("/", "\\").rstrip("\\")
    root_text = os.path.normcase(str(root)).replace("/", "\\").rstrip("\\")
    parent, sep, leaf = text.rpartition("\\")
    if not sep:
        return False
    return leaf == name and parent == root_text


def _fd_realpath(fd: int) -> Path | None:
    link = f"/proc/self/fd/{fd}"
    try:
        if os.path.exists(link):
            return Path(os.readlink(link)).resolve()
    except OSError:
        return None
    return None


def _open_flags(directory: bool) -> int:
    flags = os.O_RDONLY
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    if directory and hasattr(os, "O_DIRECTORY"):
        flags |= os.O_DIRECTORY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    return flags


def _open_root() -> tuple[int | None, Path | None, dict[str, Any] | None]:
    root, error = _configured_root()
    if error is not None or root is None:
        return None, None, error
    try:
        fd = os.open(root, _open_flags(directory=True))
    except OSError:
        return None, None, _err("plans_directory_unavailable", "The garden plans directory is not available.")
    located = _fd_realpath(fd)
    if located is None:
        located = root
    if not located.is_dir():
        os.close(fd)
        return None, None, _err("plans_directory_unavailable", "The garden plans directory is not available.")
    return fd, located, None


def _contained(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return candidate.parent == root


def _read_member(root_fd: int, root: Path, name: str) -> tuple[str | None, dict[str, Any] | None]:
    """Read one directory member without following a symlink or leaving root."""
    if not _valid_id(name):
        return None, _err(
            "invalid_plan_id",
            "Plan id must be a single .json file name in the garden plans directory.",
        )
    try:
        info = os.stat(name, dir_fd=root_fd, follow_symlinks=False)
    except OSError:
        return None, _err("not_found", f"No saved garden plan named {name}.")
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        return None, _err("rejected_path", "That plan id cannot be read.")
    if info.st_size > MAX_PLAN_BYTES:
        return None, _err("plan_too_large", "The plan file is too large to read.")
    try:
        fd = os.open(name, _open_flags(directory=False), dir_fd=root_fd)
    except OSError:
        return None, _err("rejected_path", "That plan id cannot be read.")
    try:
        opened = _fd_realpath(fd)
        if opened is not None and not _contained(root, opened):
            return None, _err("rejected_path", "That plan id cannot be read.")
        if opened is None and not hasattr(os, "O_NOFOLLOW"):
            return None, _err("rejected_path", "That plan id cannot be read.")
        confirmed = os.fstat(fd)
        if not stat.S_ISREG(confirmed.st_mode):
            return None, _err("rejected_path", "That plan id cannot be read.")
        if confirmed.st_size > MAX_PLAN_BYTES:
            return None, _err("plan_too_large", "The plan file is too large to read.")
        raw = os.read(fd, MAX_PLAN_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_PLAN_BYTES:
        return None, _err("plan_too_large", "The plan file is too large to read.")
    try:
        return raw.decode("utf-8"), None
    except UnicodeError:
        return None, _err("unreadable_plan", "The plan file is not UTF-8 text.")


def _summary(name: str, text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {"plan_id": name, "error": "malformed_plan"}
    if not isinstance(data, dict):
        return {"plan_id": name, "error": "malformed_plan"}
    item: dict[str, Any] = {"plan_id": name}
    label = data.get("label")
    title = data.get("title")
    if isinstance(label, str):
        item["label"] = label
    if isinstance(title, str):
        item["title"] = title
    if data.get("sample") is True:
        item["sample"] = True
    return item


def _list_with_dir_fd() -> dict[str, Any]:
    root_fd, root, error = _open_root()
    if error is not None or root_fd is None or root is None:
        return error or _err("plans_directory_unavailable", "The garden plans directory is not available.")
    try:
        try:
            names = sorted(os.listdir(root_fd))
        except OSError:
            return _err("plans_unreadable", "The garden plans directory could not be read.")
        plans = []
        for name in names:
            if not isinstance(name, str) or not _valid_id(name):
                continue
            text, read_error = _read_member(root_fd, root, name)
            if read_error is not None:
                if read_error["error"] in {"rejected_path", "not_found"}:
                    continue
                plans.append({"plan_id": name, "error": read_error["error"]})
                continue
            plans.append(_summary(name, text or ""))
        return {"ok": True, "plans": plans}
    finally:
        os.close(root_fd)


def _read_with_dir_fd(plan_id: object) -> dict[str, Any]:
    if not _valid_id(plan_id):
        return _err(
            "invalid_plan_id",
            "Plan id must be a single .json file name in the garden plans directory.",
        )
    root_fd, root, error = _open_root()
    if error is not None or root_fd is None or root is None:
        return error or _err("plans_directory_unavailable", "The garden plans directory is not available.")
    try:
        text, read_error = _read_member(root_fd, root, plan_id)
        if read_error is not None:
            return read_error
        try:
            data = json.loads(text or "")
        except json.JSONDecodeError:
            return _err("malformed_plan", "The plan file is not valid JSON.")
        if not isinstance(data, dict):
            return _err("malformed_plan", "The plan file must contain a JSON object.")
        return {"ok": True, "plan_id": plan_id, "plan": data}
    finally:
        os.close(root_fd)


def _list_plans() -> dict[str, Any]:
    if _use_dir_fd():
        return _list_with_dir_fd()
    root, error = _configured_root()
    if error is not None or root is None:
        return error or _err("plans_directory_unavailable", "The garden plans directory is not available.")
    return _list_portable(root)


def _read_plan(plan_id: object) -> dict[str, Any]:
    if _use_dir_fd():
        return _read_with_dir_fd(plan_id)
    if not _valid_id(plan_id):
        return _err(
            "invalid_plan_id",
            "Plan id must be a single .json file name in the garden plans directory.",
        )
    root, error = _configured_root()
    if error is not None or root is None:
        return error or _err("plans_directory_unavailable", "The garden plans directory is not available.")
    return _read_portable(root, plan_id)


def _list_portable(root: Path) -> dict[str, Any]:
    try:
        names = sorted(entry.name for entry in os.scandir(root))
    except OSError:
        return _err("plans_unreadable", "The garden plans directory could not be read.")
    plans = []
    for name in names:
        if not isinstance(name, str) or not _valid_id(name):
            continue
        text, read_error = _read_portable_member(root, name)
        if read_error is not None:
            if read_error["error"] in {"rejected_path", "not_found"}:
                continue
            plans.append({"plan_id": name, "error": read_error["error"]})
            continue
        plans.append(_summary(name, text or ""))
    return {"ok": True, "plans": plans}


def _read_portable(root: Path, plan_id: str) -> dict[str, Any]:
    text, read_error = _read_portable_member(root, plan_id)
    if read_error is not None:
        return read_error
    try:
        data = json.loads(text or "")
    except json.JSONDecodeError:
        return _err("malformed_plan", "The plan file is not valid JSON.")
    if not isinstance(data, dict):
        return _err("malformed_plan", "The plan file must contain a JSON object.")
    return {"ok": True, "plan_id": plan_id, "plan": data}


def _read_portable_member(root: Path, name: str) -> tuple[str | None, dict[str, Any] | None]:
    """Read one direct child without following a link or leaving root."""
    if not _valid_id(name):
        return None, _err(
            "invalid_plan_id",
            "Plan id must be a single .json file name in the garden plans directory.",
        )
    candidate = root / name
    if candidate.parent != root or candidate.name != name:
        return None, _err("rejected_path", "That plan id cannot be read.")
    try:
        info = os.lstat(candidate)
    except OSError:
        return None, _err("not_found", f"No saved garden plan named {name}.")
    if _is_reparse(info) or not stat.S_ISREG(info.st_mode):
        return None, _err("rejected_path", "That plan id cannot be read.")
    if info.st_size > MAX_PLAN_BYTES:
        return None, _err("plan_too_large", "The plan file is too large to read.")
    if os.name == "nt":
        raw, read_error = _read_windows_nofollow(root, candidate, info)
    else:
        raw, read_error = _read_posix_nofollow(root, candidate, info)
    if read_error is not None or raw is None:
        return None, read_error or _err("rejected_path", "That plan id cannot be read.")
    try:
        return raw.decode("utf-8"), None
    except UnicodeError:
        return None, _err("unreadable_plan", "The plan file is not UTF-8 text.")


def _read_posix_nofollow(root: Path, path: Path, info: os.stat_result) -> tuple[bytes | None, dict[str, Any] | None]:
    """Open with O_NOFOLLOW. A platform that cannot make that promise rejects the read."""
    if not hasattr(os, "O_NOFOLLOW"):
        return None, _err("rejected_path", "That plan id cannot be read.")
    flags = os.O_RDONLY | os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    try:
        fd = os.open(path, flags)
    except OSError:
        return None, _err("rejected_path", "That plan id cannot be read.")
    try:
        confirmed = os.fstat(fd)
        if not stat.S_ISREG(confirmed.st_mode) or confirmed.st_ino != info.st_ino or confirmed.st_dev != info.st_dev:
            return None, _err("rejected_path", "That plan id cannot be read.")
        if confirmed.st_size > MAX_PLAN_BYTES:
            return None, _err("plan_too_large", "The plan file is too large to read.")
        opened = _fd_realpath(fd)
        if opened is not None and not _contained(root, opened):
            return None, _err("rejected_path", "That plan id cannot be read.")
        if opened is None and not hasattr(os, "O_NOFOLLOW"):
            return None, _err("rejected_path", "That plan id cannot be read.")
        raw = os.read(fd, MAX_PLAN_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_PLAN_BYTES:
        return None, _err("plan_too_large", "The plan file is too large to read.")
    return raw, None


def _read_windows_nofollow(root: Path, path: Path, info: os.stat_result) -> tuple[bytes | None, dict[str, Any] | None]:
    """Open the file itself. FILE_FLAG_OPEN_REPARSE_POINT keeps symlinks and junctions closed."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    ]
    kernel32.GetFileInformationByHandle.argtypes = [ctypes.c_void_p, wintypes.LPVOID]
    kernel32.GetFileInformationByHandle.restype = wintypes.BOOL
    kernel32.GetFinalPathNameByHandleW.argtypes = [
        ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
    ]
    kernel32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    kernel32.ReadFile.argtypes = [
        ctypes.c_void_p, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    kernel32.ReadFile.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = wintypes.BOOL

    generic_read = 0x80000000
    share = 0x1 | 0x2 | 0x4
    open_existing = 3
    file_flag_open_reparse_point = 0x00200000
    file_attribute_normal = 0x80
    handle = kernel32.CreateFileW(
        str(path),
        generic_read,
        share,
        None,
        open_existing,
        file_attribute_normal | file_flag_open_reparse_point,
        None,
    )
    if _invalid_handle(handle):
        return None, _err("rejected_path", "That plan id cannot be read.")
    try:
        class _ByHandleFileInformation(ctypes.Structure):
            _fields_ = [
                ("dwFileAttributes", wintypes.DWORD),
                ("ftCreationTime", wintypes.FILETIME),
                ("ftLastAccessTime", wintypes.FILETIME),
                ("ftLastWriteTime", wintypes.FILETIME),
                ("dwVolumeSerialNumber", wintypes.DWORD),
                ("nFileSizeHigh", wintypes.DWORD),
                ("nFileSizeLow", wintypes.DWORD),
                ("nNumberOfLinks", wintypes.DWORD),
                ("nFileIndexHigh", wintypes.DWORD),
                ("nFileIndexLow", wintypes.DWORD),
            ]

        opened = _ByHandleFileInformation()
        if not kernel32.GetFileInformationByHandle(handle, ctypes.byref(opened)):
            return None, _err("rejected_path", "That plan id cannot be read.")
        if _windows_attributes_rejected(int(opened.dwFileAttributes)):
            return None, _err("rejected_path", "That plan id cannot be read.")
        size = (int(opened.nFileSizeHigh) << 32) + int(opened.nFileSizeLow)
        index = (int(opened.nFileIndexHigh) << 32) + int(opened.nFileIndexLow)
        if size > MAX_PLAN_BYTES or index != int(getattr(info, "st_ino", -1)):
            if size > MAX_PLAN_BYTES:
                return None, _err("plan_too_large", "The plan file is too large to read.")
            return None, _err("rejected_path", "That plan id cannot be read.")
        final = _windows_final_path(kernel32, handle)
        if not _final_path_is_child(root, path.name, final):
            return None, _err("rejected_path", "That plan id cannot be read.")
        buffer = ctypes.create_string_buffer(MAX_PLAN_BYTES + 1)
        got = wintypes.DWORD(0)
        if not kernel32.ReadFile(handle, buffer, MAX_PLAN_BYTES + 1, ctypes.byref(got), None):
            return None, _err("rejected_path", "That plan id cannot be read.")
        raw = buffer.raw[: int(got.value)]
    finally:
        kernel32.CloseHandle(handle)
    if len(raw) > MAX_PLAN_BYTES:
        return None, _err("plan_too_large", "The plan file is too large to read.")
    return raw, None


def _windows_final_path(kernel32: Any, handle: int) -> str | None:
    import ctypes

    size = 4096
    buffer = ctypes.create_unicode_buffer(size)
    written = kernel32.GetFinalPathNameByHandleW(handle, buffer, size, 0)
    if written == 0 or written >= size:
        return None
    return buffer.value


def _invalid_handle(handle: object) -> bool:
    if not handle:
        return True
    try:
        value = int(handle)
    except (TypeError, ValueError):
        return True
    return value in {-1, 2**32 - 1, 2**64 - 1}


@mcp.tool(annotations=_READ_ONLY, structured_output=False)
def list_saved_garden_plans() -> str:
    """List saved garden plans in the garden-plans directory.

    Returns plan ids, labels, and titles. Does not return plan bodies, does not
    read any other directory, and does not invent a plan when the directory is empty
    or unavailable.
    """
    return json.dumps(_list_plans())


@mcp.tool(annotations=_READ_ONLY, structured_output=False)
def read_saved_garden_plan(plan_id: str) -> str:
    """Read one saved garden plan by its file id, such as sample_raised_bed.json.

    The id is a single file name from list_saved_garden_plans. Nested paths and
    symlinks are rejected. A missing or unreadable plan is an error. This tool
    does not invent plan contents and does not write files.
    """
    return json.dumps(_read_plan(plan_id))


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
