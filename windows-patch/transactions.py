"""Serialize patch operations and publish without replacing a competing update."""
from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
from tempfile import mkstemp
import uuid

from scanner import winapi

INVALID_HANDLE = c.c_void_p(-1).value
WAIT_OBJECT_0 = 0
WAIT_ABANDONED = 0x80
WAIT_TIMEOUT = 0x102
FILE_RENAME_INFO = 3
GENERIC_READ_WRITE_AND_DELETE = 0xC0010000
FILE_SHARE_READ = 1
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x80
FILE_IN_USE_ERRORS = (32, 33, 1224)
STAGED_NAME = re.compile(r"\.tern-zh-publish-[a-z0-9_]+\.tmp")
DISPLACED_NAME = re.compile(r"\.tern-zh-displaced-[0-9a-f]{32}\.exe")

kernel = c.WinDLL("kernel32", use_last_error=True)
close_handle = winapi(kernel, "CloseHandle", w.BOOL, w.HANDLE)
create_mutex = winapi(kernel, "CreateMutexW", w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
wait_for = winapi(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
release_mutex = winapi(kernel, "ReleaseMutex", w.BOOL, w.HANDLE)
open_file = winapi(kernel, "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
set_file_info = winapi(kernel, "SetFileInformationByHandle", w.BOOL, w.HANDLE, c.c_int, w.LPVOID, w.DWORD)

class TernInUseError(RuntimeError):
    pass

class RenameInfo(c.Structure):
    _fields_ = [
        ("flags", w.DWORD), ("directory", w.HANDLE),
        ("name_length", w.DWORD), ("name", w.WCHAR * 1),
    ]

@contextmanager
def operation_lock(directory):
    normalized = os.path.normcase(str(directory.resolve()))
    key = hashlib.sha256(os.fsencode(normalized)).hexdigest()
    handle = create_mutex(None, False, "Local\\TernChinesePatch-" + key)
    if not handle:
        raise c.WinError(c.get_last_error())
    acquired = False
    try:
        result = wait_for(handle, 0)
        if result == WAIT_TIMEOUT:
            raise RuntimeError("同一个 Tern 正在汉化或还原，请等另一个窗口完成。")
        if result not in (WAIT_OBJECT_0, WAIT_ABANDONED):
            raise c.WinError(c.get_last_error())
        acquired = True
        yield
    finally:
        if acquired:
            release_mutex(handle)
        close_handle(handle)

def digest_stream(stream):
    fingerprint = hashlib.sha256()
    for block in iter(lambda: stream.read(1024*1024), b""):
        fingerprint.update(block)
    return fingerprint.hexdigest()

def digest(path):
    with path.open("rb") as stream:
        return digest_stream(stream)

def write_state(path, record):
    handle, name = mkstemp(prefix=".tern-zh-state-", suffix=".tmp", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf8", newline="\n") as stream:
            json.dump(record, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)

@contextmanager
def pinned_file(target):
    # Request write access to detect a running program's mapped executable.
    # Keep the handle open through replacement so another process cannot map that image in the meantime.
    handle = open_file(
        str(target), GENERIC_READ_WRITE_AND_DELETE, FILE_SHARE_READ, None, OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL, None,
    )
    if handle == INVALID_HANDLE:
        error = c.WinError(c.get_last_error())
        if error.winerror in FILE_IN_USE_ERRORS:
            raise TernInUseError from error
        raise error
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        close_handle(handle)
        raise
    with os.fdopen(descriptor, "rb") as stream:
        yield handle, stream

def check_replacement_available(target):
    with pinned_file(target):
        pass

def rename_pinned(handle, destination):
    encoded = str(destination).encode("utf-16-le")
    buffer = c.create_string_buffer(c.sizeof(RenameInfo) + len(encoded) + 2)
    info = RenameInfo.from_buffer(buffer)
    info.name_length = len(encoded)
    c.memmove(c.addressof(buffer) + RenameInfo.name.offset, encoded, len(encoded))
    if not set_file_info(handle, FILE_RENAME_INFO, buffer, c.sizeof(buffer)):
        raise c.WinError(c.get_last_error())

def swap_journal(target):
    return target.with_name("tern-zh-swap.json")

def recover_swap(target):
    journal = swap_journal(target)
    if not journal.is_file():
        return
    entry = json.loads(journal.read_text(encoding="utf8"))
    if not STAGED_NAME.fullmatch(entry["staged"]) or not DISPLACED_NAME.fullmatch(entry["displaced"]):
        raise RuntimeError("汉化恢复记录有误，已保留安装目录里的文件。")
    staged = target.with_name(entry["staged"])
    old = target.with_name(entry["displaced"])
    if old.exists() and not target.exists():
        if digest(old) != entry["previous"]:
            raise RuntimeError("暂存的 Tern 原文件校验失败，已保留恢复文件。")
        try:
            os.rename(old, target)
        except FileExistsError:
            pass
    if not target.is_file():
        raise RuntimeError("未找到 Tern 程序文件，已保留恢复记录。")
    old.unlink(missing_ok=True)
    staged.unlink(missing_ok=True)
    journal.unlink()

def replace_verified(source, target, wanted_hash, source_hash):
    handle, name = mkstemp(prefix=".tern-zh-publish-", suffix=".tmp", dir=target.parent)
    staged = Path(name)
    displaced = target.with_name(f".tern-zh-displaced-{uuid.uuid4().hex}.exe")
    journal = swap_journal(target)
    try:
        with os.fdopen(handle, "wb") as dest, source.open("rb") as origin:
            shutil.copyfileobj(origin, dest, length=1024*1024)
            dest.flush()
            os.fsync(dest.fileno())
        if digest(staged) != source_hash:
            raise RuntimeError("准备写入的文件校验失败，已保留当前程序。")
        with pinned_file(target) as (lock, stream):
            if digest_stream(stream) != wanted_hash:
                raise RuntimeError("Tern 文件在测试期间发生了变化，请重新运行补丁。")
            write_state(journal, {
                "staged": staged.name, "displaced": displaced.name, "previous": wanted_hash,
            })
            rename_pinned(lock, displaced)
            try:
                # Windows rename fails if the updater has already created a new destination.
                os.rename(staged, target)
            except FileExistsError as error:
                raise RuntimeError("Tern 刚刚完成官方更新，已保留新版本，请重新运行补丁。") from error
    finally:
        if journal.exists():
            recover_swap(target)
        staged.unlink(missing_ok=True)
