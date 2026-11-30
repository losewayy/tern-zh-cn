"""Read stock settings in a temporary, private Tern window."""
from contextlib import ExitStack, contextmanager
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import time

from extra_text import SPLIT_HELP

class StartupTimedOut(RuntimeError):
    pass

class StartupInfo(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
        *[(field, w.DWORD) for field in ("x", "y", "width", "height", "columns", "rows", "fill", "flags")],
        ("show", w.WORD), ("reserved_bytes", w.WORD), ("reserved2", w.LPVOID),
        ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE),
    ]

class ProcessInfo(c.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

class BasicLimit(c.Structure):
    _fields_ = [
        ("process_time", c.c_int64), ("job_time", c.c_int64), ("flags", w.DWORD),
        ("min_working_set", c.c_size_t), ("max_working_set", c.c_size_t),
        ("process_limit", w.DWORD), ("affinity", c.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD),
    ]

class JobLimit(c.Structure):
    _fields_ = [
        ("basic", BasicLimit), ("io", c.c_uint64 * 6),
        *[(field, c.c_size_t) for field in ("process_memory", "job_memory", "peak_process", "peak_job")],
    ]

def winapi(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, args
    return function

@contextmanager
def local_socket(endpoint):
    # Windows CPython does not expose AF_UNIX addresses, but Winsock accepts them.
    winsock = c.WinDLL("ws2_32")
    connect = winapi(winsock, "connect", c.c_int, c.c_size_t, c.c_void_p, c.c_int)
    last_error = winapi(winsock, "WSAGetLastError", c.c_int)
    address = struct.pack("<H108s", 1, os.fsencode(endpoint))
    with socket.socket(1, socket.SOCK_STREAM) as channel:
        if connect(channel.fileno(), address, len(address)) != 0:
            raise c.WinError(last_error())
        with channel.makefile("rb") as replies:
            def request(*arguments, timeout=7):
                command = " ".join(arguments)
                if "\n" in command or "\r" in command:
                    raise ValueError("Tern 测试命令中含有换行。")
                channel.settimeout(timeout)
                channel.sendall((command + "\n").encode("utf8"))
                line = replies.readline(16 * 1024 * 1024)
                if not line.endswith(b"\n"):
                    raise ConnectionError("Tern 的测试窗口返回了不完整的结果。")
                return json.loads(line)
            yield request

def private_directory(path):
    sid = subprocess.check_output(
        ["whoami.exe", "/user", "/fo", "csv", "/nh"], text=True,
        creationflags=subprocess.CREATE_NO_WINDOW, timeout=5,
    ).strip().split(",")[-1].strip('"')
    if not re.fullmatch(r"S-1-[\d-]+", sid):
        raise RuntimeError("无法确认当前 Windows 账号。")
    subprocess.run(
        ["icacls.exe", str(path), "/inheritance:r", "/grant:r",
         f"*{sid}:(OI)(CI)(F)", "*S-1-5-18:(OI)(CI)(F)"],
        check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=5,
    )

@contextmanager
def scanner(directory, working, token, *, use_socket=True):
    exe = directory / "tern.exe"
    cli = directory / "tern.com"
    config = working / "config"
    config.mkdir()
    (config / "settings.json").write_text('{"plugins":false}\n', encoding="utf8")
    endpoint = working / "ctl.sock"
    if len(os.fsencode(endpoint)) > 100:
        raise RuntimeError("Windows 临时目录路径太长，无法安全读取 Tern。")

    user32 = c.WinDLL("user32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    create_desktop = winapi(user32, "CreateDesktopW", w.HANDLE, w.LPCWSTR, w.LPCWSTR, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID)
    close_desktop = winapi(user32, "CloseDesktop", w.BOOL, w.HANDLE)
    create_job = winapi(kernel, "CreateJobObjectW", w.HANDLE, w.LPVOID, w.LPCWSTR)
    set_job = winapi(kernel, "SetInformationJobObject", w.BOOL, w.HANDLE, c.c_int, w.LPVOID, w.DWORD)
    assign_job = winapi(kernel, "AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)
    close = winapi(kernel, "CloseHandle", w.BOOL, w.HANDLE)
    terminate = winapi(kernel, "TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
    resume = winapi(kernel, "ResumeThread", w.DWORD, w.HANDLE)
    wait = winapi(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
    create_process = winapi(
        kernel, "CreateProcessW", w.BOOL, w.LPCWSTR, w.LPWSTR, w.LPVOID, w.LPVOID, w.BOOL,
        w.DWORD, w.LPVOID, w.LPCWSTR, c.POINTER(StartupInfo), c.POINTER(ProcessInfo),
    )

    environment = {key: value for key, value in os.environ.items() if not key.startswith("TERN_")}
    environment.update({
        "TERN_CONFIG_DIR": str(config), "STENCIL_LOG_DIR": str(working / "logs"),
        "TERN_DAEMON_SOCKET": r"\\.\pipe\tern-zh-scan-" + token,
    })
    name = "TernZhScan-" + token
    desktop = create_desktop(name, None, None, 0, 0x01FF, None)
    if not desktop:
        raise c.WinError(c.get_last_error())
    job = create_job(None, None)
    process = ProcessInfo()
    try:
        if not job:
            raise c.WinError(c.get_last_error())
        limits = JobLimit()
        limits.basic.flags = 0x2000  # Close the test window and its session daemon together.
        if not set_job(job, 9, c.byref(limits), c.sizeof(limits)):
            raise c.WinError(c.get_last_error())
        startup = StartupInfo(size=c.sizeof(StartupInfo), desktop=name, flags=1, show=0)
        command = c.create_unicode_buffer(subprocess.list2cmdline([str(exe), "--control", str(endpoint), str(config)]))
        block = c.create_unicode_buffer("\0".join(
            f"{key}={environment[key]}" for key in sorted(environment, key=str.casefold)
        ) + "\0\0")
        if not create_process(str(exe), command, None, None, False, 0x404, block, str(config), c.byref(startup), c.byref(process)):
            raise c.WinError(c.get_last_error())
        if not assign_job(job, process.process):
            terminate(process.process, 1)
            raise c.WinError(c.get_last_error())
        if resume(process.thread) == 0xFFFFFFFF:
            raise c.WinError(c.get_last_error())

        def cli_control(*arguments, timeout=7):
            reply = subprocess.run(
                [str(cli), "ctl", "--control", str(endpoint), *arguments], cwd=working, env=environment,
                capture_output=True, encoding="utf8", creationflags=subprocess.CREATE_NO_WINDOW, timeout=timeout,
            )
            if reply.returncode:
                raise RuntimeError("Tern 的测试窗口未响应。")
            return json.loads(reply.stdout)

        deadline = time.monotonic()+18
        while time.monotonic() < deadline:
            if wait(process.process, 0) == 0:
                raise RuntimeError("Tern 没有在测试窗口中启动。")
            if endpoint.exists():
                try:
                    if cli_control("state", timeout=2).get("ok"):
                        break
                except (RuntimeError, subprocess.TimeoutExpired):
                    pass
            time.sleep(.2)
        else:
            raise StartupTimedOut("Tern 测试窗口启动超时，已保留原文件。")
        with ExitStack() as connection:
            request = cli_control
            if use_socket:
                try:
                    persistent = connection.enter_context(local_socket(endpoint))
                    if persistent("state", timeout=2).get("ok"):
                        request = persistent
                except (OSError, ValueError):
                    connection.close()

            def control(*arguments, timeout=7):
                nonlocal request
                try:
                    data = request(*arguments, timeout=timeout)
                except (OSError, ValueError):
                    if request is cli_control:
                        raise
                    connection.close()
                    request = cli_control
                    data = request(*arguments, timeout=timeout)
                if not data.get("ok"):
                    raise RuntimeError("Tern 无法读取这个设置页。")
                return data

            try:
                yield control
            finally:
                try:
                    control("quit", timeout=3)
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
                    pass
    finally:
        if job:
            close(job)
        if process.process:
            wait(process.process, 3000)
            close(process.process)
            close(process.thread)
        close_desktop(desktop)

VERSION = re.compile(r"Tern \d+\.\d+\.\d+ \([0-9a-f]+\)")
SETTINGS = ".pf-doc .pf-lbl > .t, .pf-doc .pf-lbl > .h, .pf-doc .pf-sec-t, .pf-doc .pf-title, .pf-doc .pf-lead"
BUTTONS = ", .pf-doc button.btn"
NOTES = ", .pf-doc .pf-row[title], .pf-doc .pf-fn > p"
LAYOUT_PATH = re.compile(r"(?:section|header):nth-of-type\(\d+\).*")

def same_rect(left, right):
    return left is not None and right is not None and len(left) == len(right) and all(abs(a-b) <= .02 for a,b in zip(left,right))

def attach_notes(contents, rows, notes):
    label_end = ">div:nth-of-type(1)"
    for section, paragraphs in notes.items():
        for paragraph in paragraphs:
            caption, colon, detail = paragraph.partition(": ")
            if not colon or not detail:
                continue
            matches = [path for path, title in contents.items() if title == caption and path.startswith(section+">")
                       and path.count(">") == 4 and path.endswith(label_end+label_end)]
            if len(matches) != 1:
                continue
            label_path = matches[0]
            row_path = label_path.removesuffix(label_end+label_end)
            help_path = label_path.removesuffix(label_end) + ">div:nth-of-type(2)"
            if short := contents.get(help_path):
                combined = short + " " + detail
                full = rows.get(row_path, "")
                if combined in SPLIT_HELP:
                    contents[help_path] = combined
                elif full in SPLIT_HELP and full.startswith(combined):
                    contents[help_path] = full

def capture(control, pages, progress=None):
    result = {}
    pages = [page for page in pages if page not in ("sidebar", "palette-ui")]
    for index, page in enumerate(pages, 1):
        if progress is not None:
            progress(index, len(pages), page)
        try:
            control("prefs", page)
        except RuntimeError:
            continue
        if not control("tree", '.pf-nav .nav-row[aria-selected="true"]')["nodes"]:
            continue
        selector = SETTINGS + BUTTONS if page == "general" else SETTINGS
        selector += NOTES
        for _ in range(3):
            nodes = control("tree", selector)["nodes"]
            boxes = [box for box in control("dump", selector)["elements"] if box.get("visible")]
            if nodes and len(nodes) == len(boxes) and all(same_rect(node.get("rect"), box.get("rect")) for node, box in zip(nodes, boxes)):
                break
            time.sleep(.15)
        else:
            continue

        contents = {}
        notes = {}
        rows = {}
        for node, box in zip(nodes, boxes):
            if match := LAYOUT_PATH.search(box["nth"]):
                path = match.group()
                if node.get("tag") == "p":
                    notes.setdefault(path.split(">", 1)[0], []).append(node.get("text", ""))
                    continue
                if "pf-row" in node.get("class", "").split():
                    rows[path] = node.get("title", "")
                    continue
                if path in contents:
                    contents.clear()
                    break
                contents[path] = VERSION.sub("Tern <version>", node.get("text", ""))
        if contents:
            attach_notes(contents, rows, notes)
            result[page] = contents
        if page == "general":
            sidebar = {}
            for key, query, field in (
                ("title", ".pf-nav .pf-name", "text"),
                ("search", ".pf-nav input", "placeholder"),
            ):
                matches = control("tree", query)["nodes"]
                if len(matches) == 1 and (value := matches[0].get(field)):
                    sidebar[key] = value
            for index, node in enumerate(control("tree", ".pf-nav .nav-row .lbl")["nodes"]):
                if value := node.get("text"):
                    sidebar[f"name:{index}"] = value
            if sidebar:
                result["sidebar"] = sidebar
    if result:
        control("prefs", "close")
        control("palette")
        matches = control("tree", "#pal input")["nodes"]
        if len(matches) == 1 and (value := matches[0].get("placeholder")):
            result["palette-ui"] = {"search": value}
    if not result:
        raise RuntimeError("没有读到能确认位置的 Tern 设置文字。")
    return result
