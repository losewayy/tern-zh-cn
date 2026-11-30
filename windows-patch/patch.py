"""Scan the installed Tern and verify a reversible patch before replacing it."""
import argparse
import json
import mmap
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import uuid

from binary_text import Edit, make_dictionary, plan, write_output
from explorer import preserve_registration, repair_old_registration
from scanner import StartupTimedOut, capture, private_directory, scanner
from transactions import TernInUseError, check_replacement_available, digest, operation_lock, recover_swap, replace_verified, write_state

FILES = ("tern.exe", "tern.com", "conpty.dll", "OpenConsole.exe")
PATCH_REVISION = 4

def read_dictionary():
    here = Path(__file__).resolve().parent
    data = here / "lexicon.json"
    if data.is_file():
        return json.loads(data.read_text(encoding="utf8"))
    return make_dictionary(here.parent)

def compare(before, after, expected):
    if set(before) != set(after):
        raise RuntimeError("测试前后的设置页不一致，已保留原文件。")
    shown = set()
    for page, rows in before.items():
        if set(after[page]) != set(rows):
            raise RuntimeError(f"测试时 {page} 页的条目发生变化，已保留原文件。")
        for selector, english in rows.items():
            actual = after[page][selector].rstrip(" ")
            english = english.rstrip(" ")
            if actual == english:
                continue
            key = page, selector
            if expected.get(key) != actual:
                raise RuntimeError("测试时发现未预期的界面文字变化，已保留原文件。")
            shown.add(key)
    return shown

def active_record(state, fingerprint):
    if not state.is_file():
        return None
    record = json.loads(state.read_text(encoding="utf8"))
    for candidate in (record, record.get("previous")):
        if candidate and candidate["patched"] == fingerprint:
            return candidate
    return None

def original_copy(executable, restored, record):
    edits = [
        Edit(offset, bytes.fromhex(after), bytes.fromhex(before))
        for offset, before, after in record["edits"]
    ]
    write_output(executable, restored, edits, b"")
    with restored.open("r+b") as stream:
        stream.truncate(record["size"])
    if digest(restored) != record["original"]:
        raise RuntimeError("还原文件校验失败，已保留当前程序。")

def restore(executable, state, original_hash, workspace):
    metadata = active_record(state, original_hash)
    if not metadata:
        print("当前 Tern 没有对应的汉化记录，程序保持原样。")
        return
    restored = workspace / "restore.exe"
    original_copy(executable, restored, metadata)
    replace_verified(restored, executable, original_hash, metadata["original"])
    state.unlink()
    print("已还原到原版 Tern。")


def scan_pages(binary, work, name, pages, label):
    print(f"{label}，正在启动测试窗口…", flush=True)
    console = sys.stdout.isatty()
    width = 0

    def progress(index, total, page):
        nonlocal width
        filled = (index - 1) * 16 // total
        bar = "#" * filled + "-" * (16 - filled)
        message = f"{label} [{bar}] 正在读取第 {index}/{total} 页 ({page})"
        width = max(width, len(message))
        print(("\r" if console else "") + message.ljust(width), end="" if console else "\n", flush=True)

    for attempt in range(2):
        profile = work / f"{name}{attempt}"
        profile.mkdir()
        try:
            with preserve_registration(binary / "tern.exe") as restore_registration:
                with scanner(binary, profile, uuid.uuid4().hex[:12]) as control:
                    restore_registration()
                    result = capture(control, pages, progress)
            message = f"{label} [################] 完成"
            print(("\r" if console else "") + message.ljust(width), flush=True)
            width = 0
            return result
        except StartupTimedOut:
            if attempt:
                raise
            print("测试窗口启动慢，正在用新的临时窗口再试一次…", flush=True)
        finally:
            if console and width:
                print()


def apply(directory, executable, state, original_hash, work, inspect_only):
    previous = active_record(state, original_hash)
    if previous and previous.get("revision") == PATCH_REVISION:
        print("当前 Tern 已经汉化。")
        return
    version = subprocess.check_output([str(directory/"tern.com"),"--version"],creationflags=subprocess.CREATE_NO_WINDOW,encoding="utf8",timeout=5).strip()
    if not re.fullmatch(r"tern [\w.+-]+ \([0-9a-f]+\)", version):
        raise RuntimeError("没有识别到 Tern 程序。")
    dictionary = read_dictionary()
    print("正在读取 " + version + " 的设置…",flush=True)

    binary = work / "app"
    binary.mkdir()
    for name in FILES:
        source = directory/name
        if name.startswith("tern.") or source.is_file():
            shutil.copyfile(source,binary/name)
    stock = binary/"tern.exe"
    if digest(stock) != original_hash:
        raise RuntimeError("复制期间 Tern 已更新，请重新运行。")
    if previous:
        original = work / "unpatched.exe"
        original_copy(stock, original, previous)
        os.replace(original, stock)
    pages = scan_pages(binary, work, "stock", [page for page in dictionary if page not in ("*", "buttons", "commands")], "读取原版设置")

    with stock.open("rb") as source,mmap.mmap(source.fileno(),0,access=mmap.ACCESS_READ) as image:
        edits,payload,expected = plan(image,pages,dictionary)
    if not expected:
        raise RuntimeError("这个版本暂未找到能确认的译文位置。")
    print(f"已找到 {len(expected)} 条候选译文，正在打开副本核对…",flush=True)
    pristine = work / "original.exe"
    shutil.copyfile(stock, pristine)

    def verify_candidate(current_edits, current_payload, expected_rows, name):
        write_output(pristine, stock, current_edits, current_payload)
        tested_hash = digest(stock)
        label = "核对汉化效果" if name == "check" else "复核已通过的译文"
        seen = compare(pages, scan_pages(binary, work, name, pages, label), expected_rows)
        if digest(stock) != tested_hash:
            raise RuntimeError("测试副本中的 Tern 文件发生变化，已保留原文件。")
        return seen, tested_hash

    shown, tested_hash = verify_candidate(edits, payload, expected, "check")
    if not shown:
        raise RuntimeError("没有译文通过界面测试，已保留原文件。")
    if shown != set(expected):
        with pristine.open("rb") as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as image:
            edits, payload, expected = plan(image, pages, dictionary, shown)
        confirmed, tested_hash = verify_candidate(edits, payload, expected, "confirm")
        if confirmed != shown:
            raise RuntimeError("两次界面测试结果不一致，已保留原文件。")


    count = len({page for page, _ in shown} - {"sidebar", "palette-ui"})
    if inspect_only:
        print(f"在 {count} 个设置页验证了 {len(shown)} 条中文。")
        return
    record = {
        "revision": PATCH_REVISION,
        "size": pristine.stat().st_size,
        "original": digest(pristine),
        "patched": tested_hash,
        "edits": [[e.offset, e.before.hex(), e.after.hex()] for e in edits],
    }
    if previous:
        record["previous"] = {key: value for key, value in previous.items() if key != "previous"}
    write_state(state, record)
    try:
        replace_verified(stock, executable, original_hash, tested_hash)
    except (OSError, RuntimeError):
        if previous and executable.is_file() and digest(executable) == original_hash:
            write_state(state, previous)
        raise
    print(f"已汉化 {count} 个设置页中的 {len(shown)} 条文字。重新打开 Tern 即可。")

def main():
    parser = argparse.ArgumentParser(description="Tern 设置页一键汉化")
    parser.add_argument("mode",choices=("apply","restore","check"))
    default_install = (Path(os.environ.get("LOCALAPPDATA","."))/"Programs"/"Tern").resolve()
    parser.add_argument("--install-dir",type=Path,default=default_install)
    args = parser.parse_args()
    directory = args.install_dir.resolve()
    executable = directory/"tern.exe"
    # Test windows share the Windows user's registrations, even across installations.
    with operation_lock(default_install):
        recover_swap(executable)
        if not executable.is_file() or not (directory/"tern.com").is_file():
            raise RuntimeError("没有找到 Tern。请先安装 Windows 版 Tern。")
        if args.mode != "check":
            check_replacement_available(executable)
        if directory == default_install:
            repair_old_registration(executable)
        state = directory/"tern-zh-patch.json"
        current_hash = digest(executable)
        with TemporaryDirectory(prefix="tern-zh-") as temporary:
            work = Path(temporary)
            private_directory(work)
            if args.mode == "restore":
                restore(executable,state,current_hash,work)
            else:
                apply(directory,executable,state,current_hash,work,args.mode=="check")

if __name__ == "__main__":
    try:
        main()
    except TernInUseError:
        print("Tern 程序文件正被占用。请保存工作，退出 Tern 窗口和系统托盘里的 Tern，再运行补丁。",file=sys.stderr)
        sys.exit(1)
    except PermissionError:
        print("没有权限修改 Tern 文件或设置。请检查安装目录和当前 Windows 账号的权限。",file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, KeyError, RuntimeError,subprocess.SubprocessError) as error:
        print(f"汉化未完成。{error}",file=sys.stderr)
        sys.exit(1)
