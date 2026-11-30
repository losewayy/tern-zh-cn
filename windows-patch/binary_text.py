"""Find text references in a Windows Tern build and redirect them to Chinese strings."""
from collections import defaultdict
from dataclasses import dataclass
import json
import re
import struct

from extra_text import EXTRA_TEXT, SPLIT_HELP, matches, managed_description, managed_omp, relocated_addresses, short_general_heading, short_sidebar_text, sidebar_references, similar_settings_references

EXACT_ADD = {
 "Shell":"命令解释器（Shell）",
 "Empty runs your login shell (powershell.exe).":"留空则使用默认登录 Shell（powershell.exe）。",
 "What Ctrl+Shift+T and Ctrl+Shift+Enter start.":"指定 Ctrl+Shift+T 和 Ctrl+Shift+Enter 打开时启动什么。",
 "Place new blocks":"新区块的位置",
 "Where blocks opened beside the focused one go.":"决定新开的区块放在当前区块的哪一侧。",
 "Splits start in the directory of the block they split.":"分屏从原区块所在的目录启动。",
 "Where new windows and sessions on this PC start; empty is home.":"新窗口和会话的起始目录，留空则使用用户目录。",
 "At the edge of a tab":"焦点移到标签页边缘时",
 "What moving focus past a tab's edge does.":"选择焦点越过标签页边缘时的行为。",
 "Move focus left into Files":"向左移动焦点时进入文件面板",
 "From a block on the left edge, while Files shows.":"文件面板可见时，从最左侧区块继续向左移动即可进入文件面板。",
 "The terminal grid's family, or several, most wanted first; empty uses Ioskeley Mono Term.":"终端使用的字体。可以按优先顺序指定多个字体，留空则用 Ioskeley Mono Term。",
 "Bell ripple":"响铃波纹",
 "A bell also sends a ripple through the terminal from its cursor.":"响铃时，波纹会从终端光标位置向外扩散。",
 "CRT power-off":"显像管关机动画",
 "Closing the window's session switches it off like an old tube.":"关闭当前窗口的会话时，播放类似老式显像管关机的动画。",
 "The keyboard corrects words and suggests the next one in omp's and agent chats' composers, as in a messaging app.":"在 omp 和智能体聊天的输入框中自动纠正单词，并提示下一个词。",
 "Close empty sessions":"关闭空会话",
 "A session closes once its last tab closes or moves away, and the window shows the one before it; turning this on closes the empty ones now.":"当最后一个标签页关闭或移走时，关闭会话并回到前一个会话。启用时立即关闭空会话。",
 "General":"常规","Appearance":"外观","Terminal":"终端","Agents":"智能体","Databases":"数据库",
 "Keyboard":"快捷键","Lenses":"原生视图","Notebooks":"笔记本","Plugins":"插件","Sessions":"会话",
 "Hosts":"主机","Advanced":"高级","Tabs and splits":"标签页与分屏","Selection":"文本选择",
 "Text":"文字","Where they fit":"自动安排","Right":"右侧","Below":"下方",
 "Frame rate":"帧率","The GPU and graphics API the window draws with.":"窗口使用的显卡与图形 API。",
}
CSS_LABEL = re.compile(r'^\.pf-doc\s*>\s*([^{}]+?)\.[\w-]+::before\s*\{content:\s*("(?:\\.|[^"\\])*")', re.M)
def make_dictionary(repo):
    baseline = json.loads((repo / "tools/tern-0.9.23-settings.json").read_text(encoding="utf8"))["pages"]
    entries = {}
    for page, texts in baseline.items():
        known = defaultdict(set)
        for match in CSS_LABEL.finditer((repo / "compat/0.9.23" / f"prefs-{page}.css").read_text(encoding="utf8")):
            selector, quote = match.groups()
            if english := texts.get(selector):
                chinese = json.loads(quote)
                if chinese != english:
                    known[english].add(chinese)
        entries[page] = {english: next(iter(chinese)) for english, chinese in known.items() if len(chinese) == 1}
    entries["buttons"] = dict(
        line.split("\t", 1) for line in (repo / "settings-labels.tsv").read_text(encoding="utf8").splitlines()
        if "\t" in line
    )
    entries["commands"] = dict(
        line.split("\t", 1) for line in (repo / "ui-labels.tsv").read_text(encoding="utf8").splitlines()
        if "\t" in line
    )
    entries["*"] = EXACT_ADD | EXTRA_TEXT
    return entries

@dataclass(frozen=True)
class Section:
    name: str
    virtual_size: int
    virtual: int
    raw_size: int
    raw: int

@dataclass(frozen=True)
class Reference:
    displacement: int
    instruction_end: int
    length: int
    length_size: int
    target: int

@dataclass(frozen=True)
class Edit:
    offset: int
    before: bytes
    after: bytes

def read_pe(image):
    if image[:2] != b"MZ":
        raise ValueError("这不是 Windows 的 Tern 程序文件。")
    pe, = struct.unpack_from("<I", image, 0x3C)
    signature, machine, count = struct.unpack_from("<4sHH", image, pe)
    opt = pe + 24
    magic, = struct.unpack_from("<H", image, opt)
    if signature != b"PE\x00\x00" or machine != 0x8664 or magic != 0x20B or not 1 <= count <= 32:
        raise ValueError("这个 Tern 程序的文件结构暂不支持。")
    opt_size, = struct.unpack_from("<H", image, pe + 20)
    if opt_size < 152 or any(struct.unpack_from("<II", image, opt + 144)):
        raise ValueError("这个 Tern 程序带有数字签名，已保留原文件。")
    table = opt + opt_size
    sections = {}
    for i in range(count):
        raw_name, *numbers = struct.unpack_from("<8sIIII", image, table + i*40)
        name = raw_name.partition(b"\0")[0].decode("ascii")
        section = Section(name, *numbers)
        if name in sections or section.raw + section.raw_size > len(image):
            raise ValueError("Tern 程序文件结构不完整。")
        sections[name] = section
    new_header = table + count*40
    if new_header+40 > min(s.raw for s in sections.values() if s.raw) or any(image[new_header:new_header+40]):
        raise ValueError("这个 Tern 程序没有可用的翻译区段位置。")
    if max(s.raw+s.raw_size for s in sections.values()) != len(image):
        raise ValueError("这个 Tern 程序末尾有额外数据，已保留原文件。")
    section_align, file_align = struct.unpack_from("<II", image, opt+32)
    if not 512 <= file_align <= section_align <= 65536 or len(image) % file_align or ".zhui" in sections:
        raise ValueError("这个 Tern 程序的区段对齐方式暂不支持。")
    return pe, opt, count, new_header, section_align, file_align, sections

def find_references(image, code, text, wanted):
    code_end = code.raw + code.raw_size
    text_end = text.raw + text.raw_size
    refs = defaultdict(set)
    layouts = (
        ("title", rb'\x48\xc7\x44\x24\x20[\s\S]{4}\x4c\x8d\x0d[\s\S]{4}[\x48\x4c](?:\x89[\xc0-\xff]|\x8b\x8d)', 12, 16, 5, 4),
        ("title", rb'\x48\xc7\x44\x24\x20[\s\S]{4}\x4c\x8d\x35[\s\S]{4}\x4c\x89\xe1\x89\xfa\x41\x89\xd8\x4d\x89\xf1\xe8', 12, 16, 5, 4),
        ("help", rb'\x48\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d][\s\S]{4}\x48\x89[\x44\x4c\x54\x5c\x64\x6c\x74\x7c]\x24\x28[\s\S]{0,24}?\x48\xc7\x44\x24\x30[\s\S]{4}', 3, 7, -4, 4),
        ("action", rb'\x41\xb0[\s\S]\x48\x8d\x05[\s\S]{4}\x41\x0f\xb6\xd0\xc3', 6, 10, 2, 1),
        ("action", rb'\xba[\s\S]{4}\x48\x8d\x05[\s\S]{4}\xc3', 8, 12, 1, 4),
        ("placeholder", rb'\x48\x8d\x05[\s\S]{4}\xb9[\s\S]{4}\xeb[\s\S]', 3, 7, 8, 4),
    )
    # These Win64 instruction sequences pass a UTF-8 address and its byte count.
    for kind, pattern, disp, end, length, width in layouts:
        for match in re.compile(pattern).finditer(image, code.raw, code_end):
            pos = match.start()
            if kind == "help" and (image[pos+2] & 0x38) != (image[pos+9] & 0x38):
                continue
            count_pos = pos+length if length >= 0 else match.end()+length
            size = int.from_bytes(image[count_pos:count_pos+width], "little")
            if not 2 <= size <= 360:
                continue
            inst_end = code.virtual + pos + end - code.raw
            target = inst_end + struct.unpack_from("<i", image, pos+disp)[0]
            raw = target - text.virtual + text.raw
            if text.raw <= raw and raw+size <= text_end:
                literal = image[raw:raw+size]
                if literal in wanted:
                    refs[(kind, literal)].add(Reference(pos+disp, inst_end, count_pos, width, raw))
    return refs

def slot(page, path):
    if page == "sidebar":
        return "navigation" if path.startswith("name:") else "sidebar-short"
    if page == "palette-ui":
        return "placeholder"
    if re.search(r">button:nth-of-type[(]\d+[)]$", path):
        return "button"
    if path.count(">") == 4:
        if path.endswith(">div:nth-of-type(1)"):
            return "action" if page == "keyboard" else "title"
        if path.endswith(">div:nth-of-type(2)"):
            return "help"
    return "heading"

def plan(image, pages, dictionary, verified_rows=None):
    pe, opt, count, header, section_align, file_align, sections = read_pe(image)
    pending = defaultdict(set)
    rows = {}
    forced = dictionary.get("*", {})
    for page, entries in pages.items():
        for path, english in entries.items():
            if verified_rows is not None and (page, path) not in verified_rows:
                continue
            kind = slot(page, path)
            known = dictionary.get("buttons", {}) if kind == "button" else dictionary.get(page, {})
            extra = dictionary.get("commands", {}).get(english) if kind == "action" else None
            generated = managed_description(english) if kind == "help" else None
            split = SPLIT_HELP.get(english) if kind == "help" else None
            if chinese := split or forced.get(english) or generated or known.get(english) or extra:
                original = english.encode("utf8")
                if kind == "action" and english != chinese:
                    chinese = f"{chinese} · {english}"
                localized = chinese.encode("utf8")
                if original != localized:
                    pending[(kind, original)].add(localized)
                    rows[(page, path)] = (kind, original, localized)
    wanted = {original for _, original in pending}
    rdata = sections[".rdata"]
    refs = find_references(image, sections[".text"], rdata, wanted)
    image_base, = struct.unpack_from("<Q", image, opt+24)
    nav = sidebar_references(image, rdata, pages.get("sidebar", {}), image_base)
    relocated = relocated_addresses(image, sections.get(".reloc"), {name: rdata.virtual+pair[0]-rdata.raw for name, pair in nav.items()})
    nav = {name: pair for name, pair in nav.items() if name in relocated}
    short = short_sidebar_text(image, rdata, pages.get("sidebar", {}))
    omp = managed_omp(image, rdata)
    align = lambda size, block: (size+block-1)//block*block
    section_rva = align(max(s.virtual+max(s.virtual_size,s.raw_size) for s in sections.values()),section_align)
    payload = bytearray()
    positions = {}
    edits = {}
    proposed = {}
    def place(text):
        if text not in positions:
            positions[text] = section_rva + len(payload)
            payload.extend(text)
        return positions[text]

    for key, values in pending.items():
        kind, original = key
        if len(values) != 1:
            continue
        translated = next(iter(values))
        if kind == "navigation" and original in nav and len(translated) < 256:
            address, length = nav[original]
            edits[address] = struct.pack("<Q", image_base + place(translated))
            edits[length] = bytes([len(translated)])
        elif kind == "sidebar-short" and original in short and len(translated) <= len(original):
            for offset in short[original]:
                edits[offset] = translated.ljust(len(original), b" ")
        elif kind in ("heading", "help") and len(translated) <= len(original) and (offset := short_general_heading(image, rdata, original)) is not None:
            edits[offset] = translated.ljust(len(original), b" ")
        elif kind == "help" and original.startswith((b"Tern installs omp from ", b"Tern installs ovnfs from ")) and omp:
            edits.update(omp)
        elif kind == "button" and original == b"Check for updates" and len(translated) <= len(original):
            prefix = "Preparing…".encode()
            anchor = prefix + original + b"welcomed"
            spots = list(matches(image, anchor, rdata.raw, rdata.raw+rdata.raw_size))
            if len(spots) != 1:
                continue
            edits[spots[0]+len(prefix)] = translated.ljust(len(original), b" ")
        else:
            reference_kind = "title" if kind == "button" else kind
            output = translated
            candidates = refs[reference_kind, original]
            if kind == "title" and original == b"Scrollback":
                # The terminal setting and command-palette category share this label.
                following = b"Lines each terminal keeps,"
                candidates = {ref for ref in candidates if image[ref.target+len(original):ref.target+len(original)+len(following)] == following}
            if not candidates or (len(candidates) > 1 and (kind not in ("title", "help") or not similar_settings_references(candidates))):
                continue
            if any(len(output) >= 1 << (ref.length_size*8) for ref in candidates):
                continue
            for ref in candidates:
                edits[ref.displacement] = struct.pack("<i", place(output) - ref.instruction_end)
                edits[ref.length] = len(output).to_bytes(ref.length_size, "little")
        proposed[key] = translated

    for page, entries in pages.items():
        if page in ("sidebar", "palette-ui"):
            continue
        for path, english in entries.items():
            if path.startswith("header:") and english.encode() in nav:
                key = ("navigation", english.encode())
                if key in proposed:
                    rows[page, path] = (*key, proposed[key])
    if not payload:
        raise ValueError("没找到可以确认的界面文字。")
    raw_size = align(len(payload),file_align)
    initialized, = struct.unpack_from("<I", image, opt+8)
    edits[pe+6] = struct.pack("<H", count+1)
    edits[opt+8] = struct.pack("<I", initialized+raw_size)
    edits[opt+56] = struct.pack("<I", align(section_rva+len(payload),section_align))
    edits[header] = struct.pack("<8sIIIIIIHHI",b".zhui",len(payload),section_rva,raw_size,len(image),0,0,0,0,0x40000040)
    reversible = [Edit(offset,image[offset:offset+len(after)],after) for offset,after in sorted(edits.items())]
    if any(a.offset+len(a.before)>b.offset for a,b in zip(reversible, reversible[1:])):
        raise ValueError("找到重叠的定位，已保留原文件。")
    return reversible, bytes(payload).ljust(raw_size,b"\0"), {
        (page,path):localized.decode("utf8") for (page,path),(kind,original,localized) in rows.items()
        if proposed.get((kind,original)) == localized
    }

def write_output(original, destination, edits, payload):
    with original.open("rb") as source, destination.open("wb") as dest:
        pos=0
        for edit in edits:
            if edit.offset<pos:
                raise ValueError("补丁数据位置有误。")
            dest.write(source.read(edit.offset-pos))
            if source.read(len(edit.before))!=edit.before:
                raise ValueError("Tern 程序在读取时发生变化。")
            dest.write(edit.after)
            pos=edit.offset+len(edit.before)
        for block in iter(lambda:source.read(1024*1024),b""):
            dest.write(block)
        dest.write(payload)

