"""Text sources shared by the settings sidebar and command palette."""
import struct
from pathlib import Path

EXTRA_TEXT = {
    "Explorer integration": "资源管理器集成",
    "Open in Tern on folders, and Tern under Open with for text, code, images, databases and notebooks.": "在文件夹右键菜单和常用文件的「打开方式」中加入 Tern.",
    "New builds come from build.stencil.so. Restart to update installs one at once.": "从 build.stencil.so 获取新版。点击「重启以更新」即可安装。",
    "Check every hour, download new builds in the background and install them when you quit.": "每小时检查一次，后台下载新版，在退出 Tern 时安装.",
    "Tern installs omp from build.stencil.so, keeps it up to date, puts it first on PATH in its terminals and links it where your shell finds it.": "Tern 安装 omp（来自 build.stencil.so），负责更新并将它优先加入终端 PATH，Shell 也能找到它。",
    "Settings": "设置",
    "System": "系统",
    "Updates": "更新",
    "Search settings": "搜索设置",
    "Run a command or go to a pane…": "运行命令或跳转到窗格…",
}

# Treat a setting's main description and its supplemental note as one exact string.
SPLIT_HELP = dict(
    line.split("\t", 1) for line in Path(__file__).with_name("settings-help.tsv").read_text(encoding="utf8").splitlines()
    if line
)

def matches(image, needle, start, end):
    position = start
    while (position := image.find(needle, position, end)) >= 0:
        yield position
        position += 1

def sidebar_references(image, rdata, entries, image_base):
    names = [value.encode("utf8") for key, value in entries.items() if key.startswith("name:")]
    if len(names) < 6 or any(not 2 <= len(name) <= 100 for name in names):
        return {}
    lengths = bytes(map(len, names))
    end = rdata.raw + rdata.raw_size
    candidates = []
    for position in matches(image, lengths, rdata.raw, end):
        if position % 8:
            continue
        table = (position + len(names) + 7) // 8 * 8
        if table + len(names)*8 > end:
            continue
        addresses = struct.unpack_from(f"<{len(names)}Q", image, table)
        offsets = [a - image_base - rdata.virtual + rdata.raw for a in addresses]
        if all(
            rdata.raw <= offset <= end-len(name) and image[offset:offset+len(name)] == name
            for offset, name in zip(offsets, names)
        ):
            candidates.append((position, table))
    if len(candidates) != 1:
        return {}
    position, table = candidates[0]
    return {name: (table + 8*i, position+i) for i, name in enumerate(names)}

def relocated_addresses(image, section, table):
    if section is None or not table:
        return {}
    pending = {rva: name for name, rva in table.items()}
    found = set()
    cursor = section.raw
    end = cursor+min(section.virtual_size, section.raw_size)
    while cursor+8 <= end and pending.keys() - found:
        page, size = struct.unpack_from("<II", image, cursor)
        if size < 8 or size % 2 or cursor+size > end:
            break
        for (entry,) in struct.iter_unpack("<H", image[cursor+8:cursor+size]):
            if entry >> 12 == 10:
                rva = page+(entry & 0xfff)
                if rva in pending:
                    found.add(rva)
        cursor += size
    return {pending[rva] for rva in found}

def short_general_heading(image, rdata, literal):
    endings = {
        b"Updates": b"pf-status",
        b"System": b"Tabs and splits",
        b"Scrolling": b"Smooth scrollingEase mouse-wheel steps",
        b"Rendering": b"Software rendering: no usable GPU",
        b"The GPU and graphics API the window draws with.": b"Glass, blurs ",
    }
    if literal not in endings:
        return None
    spots = list(matches(image, literal+endings[literal], rdata.raw, rdata.raw+rdata.raw_size))
    return spots[0] if len(spots) == 1 else None

def short_sidebar_text(image, rdata, entries):
    original = b"SettingsSearch settings"
    if entries.get("title") != "Settings" or entries.get("search") != "Search settings":
        return {}
    spots = list(matches(image, original, rdata.raw, rdata.raw+rdata.raw_size))
    if len(spots) != 1:
        return {}
    positions = [spots[0] + len(b"Settings")]
    shortcut_hint = list(matches(image, "Search settings  ⌘F".encode(), rdata.raw, rdata.raw+rdata.raw_size))
    if len(shortcut_hint) == 1:
        positions.extend(shortcut_hint)
    return {b"Settings": [spots[0]], b"Search settings": positions}

def managed_description(english):
    if not english.startswith("Tern installs ovnfs from ") or len(english) < 140:
        return None
    omp = next(key for key in EXTRA_TEXT if key.startswith("Tern installs omp from "))
    tail = " A running ovnfs daemon moves to a new version on ovnfs restart."
    expected = omp.replace("omp from", "ovnfs from") + tail
    if not expected.startswith(english):
        return None
    return EXTRA_TEXT[omp].replace(" omp（", " ovnfs（") + tail

def managed_omp(image, rdata):
    first = b"Tern installs "
    tail = b" from build.stencil.so, keeps it up to date, puts it first on PATH in its terminals and links it where your shell finds it."
    # Preserve the format string's size markers and its runtime package name.
    template = bytes([len(first)]) + first + b"\xc0" + bytes([len(tail)]) + tail + b"\0"
    locations = list(matches(image, template, rdata.raw, rdata.raw+rdata.raw_size))
    if len(locations) != 1:
        return {}
    start = locations[0]+1
    return {
        start: "Tern 安装   ".encode(),
        start+len(first)+2: "（来自 build.stencil.so），负责更新并将它优先加入终端 PATH，Shell 也能找到它。".encode().ljust(len(tail), b" "),
    }

def similar_settings_references(candidates):
    if len(candidates) < 2:
        return True
    return len({ref.target for ref in candidates}) == 1
