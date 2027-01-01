"""Read unindexed EBPro business windows and transplant same-size screen records."""

import re
import struct
from dataclasses import dataclass
from pathlib import Path
from portable_weintek import native


@dataclass(frozen=True)
class Window:
    title: str
    size: tuple
    start: int
    records: int
    count: int
    part_ref: bytes = b"\x01\x80"


def windows(body):
    """Recognize EBPro single-layer window headers, including translated layer names."""
    for m in re.finditer(rb"\x01\0\0\0\xff\xfe\xff", body):
        i = m.start()
        if i + 8 > len(body):
            continue
        end = i + 8 + 2 * body[i + 7]
        if end + 42 > len(body):
            continue
        width, height = struct.unpack_from("<II", body, end)
        if not (1 <= width <= 8192 and 1 <= height <= 8192):
            continue
        layer_size = struct.unpack_from("<H", body, end + 40)[0]
        at = end + 42 + layer_size
        if not body.startswith(b"\x2d\xff\xfe\xff", at + 6):
            continue
        part_ref = body[at + 4 : at + 6]
        if not 0x8000 < struct.unpack("<H", part_ref)[0] < 0x9000:
            continue
        count = struct.unpack_from("<I", body, at)[0]
        if not 1 <= count <= 100000 or at + 578 > len(body):
            continue
        title = body[i + 8 : end].decode("utf-16le")
        yield Window(title, (width, height), i, at + 578, count - 1, part_ref)


def inspect_file(path):
    path = Path(path)
    if path.suffix.lower() not in (".emtp", ".cmtp"):
        raise ValueError("需要 EMTP 或 CMTP")
    _, body = native.decode(path.read_bytes())
    return body, list(windows(body))


def string_end(data, pos):
    """Advance over an MFC Unicode CString without interpreting its contents."""
    if pos < 0 or pos + 4 > len(data) or not data.startswith(native.MARK, pos):
        raise ValueError("记录字符串边界错误")
    units = data[pos + 3]
    pos += 4
    if units == 255:
        units = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        if units == 65535:
            raise ValueError("超长字符串布局未识别")
    end = pos + units * 2
    if end > len(data):
        raise ValueError("记录字符串不完整")
    return end


# CPart and CDrawObject use separate MFC class references. Validate each
# candidate against both the declared object count and the enclosing slot.
# Some group/graphic record layouts start with a binary schema, not a CString.
PART_SCHEMA = rb"(?:[\x10-\x7f]\xff\xfe\xff|(?:\x55\x04|[\x25\x4a]\x01|\x3d\x03|\x47\x08|\x60\x02|\x46\x09)\0\x06\0|\x44\x06\0\x04\0)"
DRAW = re.compile(rb"[\x11-\x1f]\x80[\x01-\x0f]")


DRAW_CLASS = b"\xff\xff\x01\x00\x0b\x00CDrawObject"


def class_markers(body, headers=None):
    # In older layouts the first primitive is defined inside a user page.
    # MFC then uses a two-byte ordinal even when the ordinal exceeds 255.
    rows = list(windows(body)) if headers is None else headers
    refs = {w.part_ref for w in rows}
    if len(refs) != 1:
        raise ValueError("工程窗口元件类引用不一致")
    part = refs.pop()
    schema = re.escape(part) + PART_SCHEMA
    position = body.find(DRAW_CLASS)
    if position < 0:
        return re.compile(schema)
    following = position + len(DRAW_CLASS) + 190
    ref = body[following : following + 2]
    if not (
        following + 2 < len(body) and ref[1] in range(0x81, 0x90) and body[following + 2] in range(1, 16)
    ):
        # Graphic objects can be separated by hundreds of kB. A primitive at
        # the start of another window gives an unambiguous ordinal candidate.
        candidates = {
            body[w.records : w.records + 2]
            for w in rows
            if w.records > following
            and w.count
            and w.records + 3 < len(body)
            and 0x80 <= body[w.records + 1] < 0x90
            and body[w.records : w.records + 2] != part
            and 1 <= body[w.records + 2] <= 15
        }
        if len(candidates) == 1:
            ref = candidates.pop()
        else:
            ref = bytes([draw_reference(body), 128])
    return re.compile(schema + b"|" + re.escape(DRAW_CLASS) + b"|" + re.escape(ref) + rb"[\x01-\x0f]")


def split_page(body, w, following, *, markers=None):
    if w.count == 0:
        # EBPro descriptors vary by 194 bytes, so at most one candidate
        # can end on a four-byte empty-slot boundary.
        for at in (w.records, w.records - 194):
            gap = following.start - at
            if 0 <= gap <= 4 * 1999 and gap % 4 == 0 and not any(body[at : following.start]):
                return [], gap // 4
        raise ValueError(f"{w.title} 空窗口描述长度不匹配")
    limit = following.start
    lo = w.records - 194
    if markers is None:
        markers = class_markers(body)
    offsets = [m.start() for m in markers.finditer(body, lo, limit)]
    if len(offsets) != w.count or not offsets or offsets[0] not in (lo, w.records - 2, w.records):
        raise ValueError(f"{w.title} 的窗口描述或元件边界未识别 ({len(offsets)}/{w.count})")
    # Unused slots are four zero bytes each. Static labels end with a
    # reserved zero block, which must not be mistaken for an empty slot.
    tail = body[offsets[-1] : limit]
    pad = len(tail) - len(tail.rstrip(b"\0"))
    if not tail.startswith(w.part_ref):
        if tail[2] not in (2, 4, 5):
            raise ValueError(f"{w.title} 末尾图元的长度不能确定")
        pad = len(tail) - 192
    elif tail[2] == 64:
        # List styles have a fixed suffix but the last visible value can
        # be followed by hundreds of zeros, independently of unused slots.
        fields = native.fields(tail)
        if len(fields) < 15:
            raise ValueError("选单字段不完整")
        pad = len(tail) - fields[-1][1] - 4663
    elif (
        tail[2:7] == b"\x47\x08\0\x06\0"
        and w.title == "EasyAccess 2.0 Setting"
        and tail.rstrip(b"\0").endswith(b"\x00\x00\x0a\x00\x00\x00\x01")
    ):
        pad -= 9
    elif tail.startswith(b"\x01\x80\x60\x02\0\x06\0") and w.title == "Contacts Editor":
        # The two-column contact list ends with a zero style byte after
        # the last column. Do not count that byte as an unused window.
        if len(tail) < 311 or tail[261:263] != b"\x02\x02":
            raise ValueError("联系人窗口的列布局未识别")
        column = 263
        for _ in range(2):
            if column + 7 > len(tail) or tail[column : column + 5] != b"\x01\0\x02\0\0":
                raise ValueError("联系人窗口的列长度未识别")
            column += 12 + struct.unpack_from("<H", tail, column + 5)[0]
        pad = len(tail) - column
    elif tail[2] == 85 and len(tail) >= 261 and tail[249:253] == bytes(4):
        # The variant with no first coordinate vector ends after the second
        # coordinate vector and its empty child count.
        pad = len(tail) - 261 - 2 * struct.unpack_from("<I", tail, 253)[0]
    elif tail[2] == 21:
        # The 53-byte font/style tail can itself end with 38, 39 or
        # 41 zeros. Measure from the font field, not the last nonzero.
        fields = native.fields(tail)
        if len(fields) != 14:
            raise ValueError(f"{w.title} 文字字段数不匹配")
        # Styled labels carry a further variable-length state table.
        if not tail.rstrip(b"\0").endswith((b"\x17\x20", b"\x17\x10", b"\x17\x04")):
            pad = len(tail) - fields[13][1] - 53
    if not 0 <= pad <= 4 * 1999 or pad % 4 or (pad and any(tail[-pad:])):
        raise ValueError(f"{w.title} 空窗口槽不匹配")
    offsets.append(limit - pad)
    records = [body[a:z] for a, z in zip(offsets, offsets[1:])]
    for r in records:
        # Extended primitives are opaque and stay in place. A short record
        # cannot be trusted as the next record's boundary.
        if len(r) < 64 or (not r.startswith(w.part_ref) and len(r) < 192):
            raise ValueError(f"{w.title} 元件记录长度未识别")
    return records, pad // 4


def draw_reference(body):
    i = body.index(b"CDrawObject")
    # Class references differ by model. Use the first repeated primitive.
    match = DRAW.search(body, i + 11, i + 4096)
    if not match:
        raise ValueError("未识别图元类")
    return match[0][0]


def business_pages(body, headers):
    names = [w.title for w in headers]
    if any(w.part_ref != b"\x01\x80" for w in headers):
        raise ValueError("当前元件类编号只能用于工程清点")
    if names.count("Backup") != 1 or names.count("Keypad 1 - Integer") != 1:
        raise ValueError("未找到唯一的系统窗口边界 Backup / Keypad 1 - Integer")
    first = names.index("Backup") + 1
    last = next(i for i, w in enumerate(headers) if w.title == "Keypad 1 - Integer")
    slot = 10
    pages = []
    markers = class_markers(body, headers)
    for w, nxt in zip(headers[first:last], headers[first + 1 : last + 1]):
        records, gap = split_page(body, w, nxt, markers=markers)
        pages.append((slot, w, records))
        slot += gap + 1
    if slot != 50 or not pages:
        raise ValueError("业务窗口编号不能与键盘窗口 50 对齐")
    return pages


def system_anchor(headers):
    names = {w.title for w in headers}
    if "Backup" in names:
        if "System Flat NumPad" in names:
            return 90
        if (
            len(headers) > 1
            and headers[1].size in ((480, 800), (600, 1024), (768, 1024))
            and "Wechat Code" in names
        ):
            return 82
    return None


def project_pages(body, headers):
    """Keep user pages in gaps between standard keypads and account windows."""
    names = [w.title for w in headers]
    anchor = system_anchor(headers)
    if anchor is None:
        return custom_pages(body, headers)
    if names.count(SYSTEM_NAMES[anchor]) != 1 or names.count("Backup") != 1:
        raise ValueError("工程系统窗口重名，不能确认窗口编号")
    pages, keypad = numbered_pages(body, headers)
    ids = {i: w.title for i, w, _ in pages}
    if (
        keypad != 50
        or ids.get(anchor) != SYSTEM_NAMES[anchor]
        or names.index("Backup") + 1 != headers.index(pages[0][1])
    ):
        raise ValueError(f"系统窗口与 10、50、{anchor} 号窗口槽未对齐")
    extra = PORTRAIT_SYSTEM_NAMES if anchor == 82 else {}
    return [(i, w, rs) for i, w, rs in pages if w.title not in (SYSTEM_NAMES.get(i), extra.get(i))]


PORTRAIT_SYSTEM_NAMES = {
    66: "ASCII Small(translucent)",
    67: "ASCII Upper S(translucent)",
    68: "ASCII Lower S(translucent)",
    77: "EasyAccess 2.0 Setting",
}


SYSTEM_NAMES = {
    **{49 + i: f"Keypad {i} - Integer" for i in range(1, 7)},
    56: "Keypad 7 - HEX",
    57: "Keypad 8 - Floating",
    58: "Keypad 9 - Numeric",
    59: "Keypad 10 - Integer(translucent)",
    60: "ASCII Middle",
    61: "ASCII Small",
    62: "ASCII Upper M",
    63: "ASCII Lower M",
    64: "ASCII Upper S",
    65: "ASCII Lower S",
    66: "ASCII Middle(translucent)",
    67: "ASCII Upper M(translucent)",
    68: "ASCII Lower M(translucent)",
    70: "Login & Logout",
    71: "Add account",
    72: "Delete account",
    73: "Set privilege",
    74: "Set password",
    76: "EasyAccess 2.0 Setting",
    77: "EasyAccess 2.0 Proxy Setting",
    78: "Contacts Editor",
    80: "Screen Saver",
    81: "Warning Message",
    82: "Wechat Code",
    83: "System Standard ASCII",
    84: "System Standard ASCII Lower",
    85: "System Standard ASCII Upper",
    86: "System Standard NumPad",
    87: "System Flat ASCII",
    88: "System Flat ASCII Lower",
    89: "System Flat ASCII Upper",
    90: "System Flat NumPad",
}


def window_table_end(body, headers):
    terminator = bytes(257 * 4) + b"\xff\xff\xff\0\xff\xfe\xff"
    svr = headers[0].title == "Common Window" and headers[0].size == (1024, 748)
    if svr:
        terminator = bytes(258 * 4) + native.string("Local HMI")
    if body.count(terminator, headers[-1].records) != 1:
        raise ValueError("无法定位工程的末尾窗口槽")
    return body.index(terminator, headers[-1].records)


def numbered_pages(body, headers):
    """Walk the 2,000 saved slots backwards from the reserved block."""
    markers = class_markers(body, headers)
    svr = headers[0].title == "Common Window" and headers[0].size == (1024, 748)
    following = Window("", (0, 0), window_table_end(body, headers), 0, 0)
    slot = 2000
    pages = []
    keypad = None
    # Reconstruct every slot in reverse, including user pages in system ranges.
    for w in reversed(headers):
        records, gap = split_page(body, w, following, markers=markers)
        slot -= gap + 1
        if w.title == "Keypad 1 - Integer":
            if keypad is not None:
                raise ValueError("重复的键盘窗口，不能核对编号")
            keypad = slot
        pages.append((slot, w, records))
        following = w
        if slot <= 10:
            break
    if svr:
        ids = {i: w.title for i, w, _ in pages}
        if (
            slot != 10
            or ids.get(70) != "EasyAccess 2.0 Setting"
            or ids.get(71) != "EasyAccess 2.0 Proxy Setting"
        ):
            raise ValueError("cMT-SVR 系统窗口与 10、70、71 号窗口槽不一致")
    elif slot != 10 or keypad is None:
        raise ValueError("工程与 10 号首页或键盘不对齐")
    return list(reversed(pages)), keypad


def custom_pages(body, headers):
    """Inventory older projects even when the first keypad is at slot 200."""
    pages, keypad = numbered_pages(body, headers)
    if keypad is None:
        return [(i, w, rs) for i, w, rs in pages if i not in (70, 71)]
    return [
        (i, w, rs)
        for i, w, rs in pages
        if not (keypad <= i <= keypad + 15 and w.title.startswith(("Keypad", "ASCII ")))
    ]


def archive(records, slot):
    # Offline CArchive input for MtCodec, never sent to the system clipboard.
    out = bytearray(80)
    struct.pack_into("<H", out, 14, slot)
    out.extend(struct.pack("<H", len(records)))
    classes = {}
    for i, r in enumerate(records):
        cls = b"CPartObject" if r[0] == 1 else b"CDrawObject"
        if cls not in classes:
            classes[cls] = 0x8001 + i + len(classes)
            out.extend(b"\xff\xff\x01\0\x0b\0" + cls)
        else:
            out.extend(struct.pack("<H", classes[cls]))
        out.extend(r[2:] if r[0] == 1 else r[2:139])
    return out


def read_project(path, codec, parse):
    from tempfile import TemporaryDirectory
    import local610

    body, headers = inspect_file(path)
    pages = []
    mt = Path(path).suffix.lower() == ".emtp"
    draw = draw_reference(body)
    from portable_weintek import source_view

    native_pages = business_pages(body, headers)
    with TemporaryDirectory() as tmp:
        packet = Path(tmp) / "objects.bin"
        for slot, window, records in native_pages:
            packet.write_bytes(archive(records, slot))
            decoded = parse(codec, path=packet)[0]
            objects = decoded.get("objects", [])
            if len(objects) != window.count or decoded.get("declaredObjectCount") != window.count:
                raise ValueError(f"窗口 {slot} 的第二次解析数量不匹配")
            for i, (raw, obj) in enumerate(zip(records, objects)):
                if mt:
                    if raw[0] != 1 and raw[2] != 4:
                        raise ValueError(f"窗口 {slot} 含非矩形图元")
                    # Clipboard coordinates assume fixed-length field 11. Native
                    # archives store a variable-length string before the action.
                    if raw[0] == 1 and raw[2] in (21, 23, 25, 29, 30, 33):
                        fix_mt_control(raw, obj)
                    continue
                try:
                    item = local610.decode_control(raw, draw)
                except (ValueError, KeyError, IndexError, struct.error) as ex:
                    raise ValueError(f"窗口 {slot} 元件 {i} 未适配: {ex}") from ex
                for key in (
                    "securityClass",
                    "enableCondition",
                    "holdTimeSec",
                    "dynamicLimit",
                    "separateWriteAddr",
                    "writeAddress",
                ):
                    if obj.get(key):
                        item[key] = obj[key]
                if raw[0] == 1 and raw[2] == 27:
                    item["feedbackSwitch"] = True
                objects[i] = item
            pages.append(dict(id=slot, title=window.title, objects=objects))
    return dict(
        canvas=list(headers[1].size),
        pages=pages,
        macros=bool(source_view.macros(body)),
        recipes=bool(source_view.recipes(body)),
        sampling=bool(source_view.sampling(body)),
        devices=device_count(body) > 1,
        nativeWindows=[
            dict(id=i, title=w.title, canvas=list(w.size), count=len(rs)) for i, w, rs in native_pages
        ],
    )


def device_count(body):
    marker = native.string("Local HMI") + b"\xff\x00"
    if body.count(marker) != 1:
        raise ValueError("设备表标记不唯一")
    return struct.unpack_from("<H", body, body.index(marker) - 2)[0]


def fix_mt_control(raw, obj):
    fields = native.fields(raw)
    typ = raw[2]
    caption = 13 if typ == 23 else 23 if typ in (29, 30) else 12
    x, y, right, bottom = struct.unpack_from("<4i", raw, fields[caption][0] - 63)
    obj.update(x=x, y=y, w=right - x, h=bottom - y)
    action = fields[11][1]
    if typ == 33:
        obj.update(
            funcMode={0: "change", 2: "popup", 3: "close"}.get(raw[action], str(raw[action])),
            targetWindow=struct.unpack_from("<H", raw, action + 2)[0],
        )
    if typ in (29, 30) and raw[action + 1] == 0:
        obj.update(digits=raw[action + 2], decimals=raw[action + 3])
        if typ == 29:
            obj["devMin"], obj["devMax"] = struct.unpack_from("<2d", raw, action + 4)


def mt_class_edits(body, added):
    """Relocate class references after inserting CPart/CDraw instances into a blank MT."""
    char = body.index(b"CCharDouble")
    tag = body.index(b"CTagObject")
    ab = body.index(b"stABStructInfo")
    for start, end, code, count in (
        (char, ab, 0x81FB, 42),
        (ab, tag, 0x8438, 155),
        (tag, len(body), 0x8441, 27),
    ):
        old = struct.pack("<H", code)
        if body.count(old, start, end) != count:
            raise ValueError(f"未适配的 MT 模板引用表 {code:04x}")
        for _ in range(count):
            at = body.index(old, start, end)
            yield at, at + 2, struct.pack("<H", code + added)
            start = at + 2


def transplant(source, template, target):
    """Keep window records intact. Target owns all system pages and project settings."""
    import local610

    body, headers = inspect_file(source)
    pages = business_pages(body, headers)
    raw = template.read_bytes()
    head, base = native.decode(raw)
    slots = list(windows(base))
    first = next(w for w in slots if w.title == "WINDOW_010")
    last = next(w for w in slots if w.title == "Keypad 1 - Integer")
    if first.count or first.records + 156 != last.start or first.size != headers[1].size:
        raise ValueError("模板非空或分辨率不符")
    a = pages[0][1].start
    z = next(w.start for w in headers if w.title == "Keypad 1 - Integer")
    data = bytearray(body[a:z])
    added = len(pages) - 1
    ref = draw_reference(base)
    for slot, w, records in pages:
        if not records:
            continue
        pos = w.records - a
        pos = data.index(records[0], pos - 194, pos + len(records[0]))
        for record in records:
            if data[pos : pos + len(record)] != record:
                raise ValueError(f"窗口 {slot} 原始记录错位")
            if record[0] != 1:
                data[pos] = ref
            pos += len(record)
        added += len(records)
    edits = [(first.start, last.start, data)]
    if template.suffix.lower() == ".emtp":
        edits.extend(mt_class_edits(base, added))
    else:
        profile = local610.PROFILES["%dx%d" % first.size]
        if native.digest(raw) != profile[0]:
            raise ValueError("cMT 模板指纹不匹配")
        edits.extend(local610.class_edits(base, profile, added))
    new = native.splice(base, edits)
    out = native.encode(head, new)
    if native.decode(out)[1] != new:
        raise ValueError("目标工程容器回读失败")
    target.write_bytes(out)
    b, ws = inspect_file(target)
    recovered = business_pages(b, ws)
    if len(recovered) != len(pages):
        raise ValueError("业务窗口数变化")
    for (i, w, rs), (j, v, vs) in zip(pages, recovered):
        if (i, w.title, w.size, w.count) != (j, v.title, v.size, v.count):
            raise ValueError("目标窗口属性回读不一致")
        for r, t in zip(rs, vs, strict=True):
            expected = r if r[0] == 1 else bytes([ref]) + r[1:]
            if t != expected:
                raise ValueError(f"窗口 {i} 原始元件回读失败")
    return native.digest(out)


def target_template(home, canvas, to_cmt):
    import local610

    key = "%dx%d" % tuple(canvas)
    if to_cmt:
        local610.template(home, canvas)
        return Path(home) / "project" / f"template_{key}.cmtp"
    path = Path(__file__).resolve().parent / "work" / "native610" / "BlankMT.emtp"
    if key != "1024x600" or not path.is_file():
        raise ValueError("尚无匹配的 6.10 MT 空白模板 " + key)
    if (
        native.digest(path.read_bytes())
        != "4d5ee56e021a2e93402617dafe533435472f39442a7359c4cf94bcc805474399"
    ):
        raise ValueError("MT 空白模板指纹不符")
    return path
