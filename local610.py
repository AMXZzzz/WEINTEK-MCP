"""Screen-only adapter for exact, unmodified 6.10.02.392 factory files.
Uses the public assembly library's container, binding, layout and inspection APIs.
No template is installed into the upstream 6.09 builder.
"""

import struct
import uuid
from pathlib import Path

from portable_weintek import drawing, layout, source_view, typed_controls
from portable_weintek import native as n

# SHA256, window 10, static label and length, navigation donor, CCharDouble,
# CTagObject, CEBLabelString, CDrawObject reference. Offsets are payload-relative.
PROFILES = {
    "480x800": (
        "60d41b46a3cb6c6a071c95d6d15af7fe14c9a960bf93fed3f395cc3d8bc898c5",
        6099844,
        6085554,
        441,
        6083272,
        6540133,
        6861077,
        6865399,
        18,
    ),
    "600x1024": (
        "67377e797fba5b6c5ee9b856b8cdb058ad8e02f69fa643208871ba5088122c91",
        6099844,
        6085554,
        441,
        6083272,
        6652740,
        6973684,
        6978006,
        18,
    ),
    "768x1024": (
        "f24f7f44958d522321bd05a6edb1a946c63377addd809c5bb23eb3dd95e36146",
        6099844,
        6085554,
        441,
        6083272,
        6652740,
        6972540,
        6976862,
        18,
    ),
    "1920x1080": (
        "f03175d326fc67e3d6b06ea81830533d34ae10f73f1b47c218742b873e7de90b",
        2746693,
        2732511,
        441,
        2730229,
        3299589,
        3947949,
        3952271,
        18,
    ),
    "1080x1920": (
        "afdc515dfd75ff9749160ee64c52b8f92f71ceaf634668e1f62c2a822e33f2c1",
        2746693,
        2732511,
        441,
        2730229,
        3299589,
        3947949,
        3952271,
        18,
    ),
    "800x480": (
        "14cd2de65391445f581c66dcf31151624ea94d764df1ba513a487de91bee4ea3",
        6101332,
        6087150,
        441,
        6084868,
        6654228,
        7302470,
        7306792,
        19,
    ),
    "1024x600": (
        "c4de704940d939f82d5b1f180d66f7312d812708f2a65e3002936e0cc7899c81",
        6101332,
        6085351,
        413,
        6084455,
        6654228,
        7302470,
        7306792,
        18,
    ),
    "1024x768": (
        "c89531b602c560d342ea26a3cdf7175d66276c2f3797233af47097e0fd038a65",
        6014243,
        6000061,
        441,
        5997779,
        6567139,
        7215381,
        7219703,
        19,
    ),
    "1280x800": (
        "cf18efe00ba33d3fc9c874636612fc38e48c34de7db895344cec1d0316f1596a",
        6014243,
        6000061,
        441,
        5997779,
        6567137,
        7215379,
        7219701,
        19,
    ),
}
SCHEMA = "weintek-mcp/screen-index/1"

# MFC ordinals from each unmodified portrait template. The 768-wide
# factory project contains a second EasyAccess page, with 13 extra entries.
PORTRAIT_CLASSES = {
    "480x800": (0x8218, 49, 0x8317, 0x8338),
    "600x1024": (0x8287, 49, 0x8386, 0x83A7),
    "768x1024": (0x8287, 62, 0x8397, 0x83B8),
}


def template(home, canvas):
    key = "%dx%d" % tuple(canvas)
    if key not in PROFILES:
        raise ValueError("没有该尺寸的 6.10 适配，选择 " + ", ".join(PROFILES))
    path = Path(home) / "project" / ("template_" + key + ".cmtp")
    raw = path.read_bytes()
    if n.digest(raw) != PROFILES[key][0]:
        raise ValueError(f"模板版本或指纹不符，未写入 {path}")
    return raw, PROFILES[key]


def class_edits(b, profile, added):
    # MFC object insertion shifts subsequent class IDs, never global replace.
    char, tag, label = profile[5:8]
    delta = int(char != 3299589)
    char_code, count, tag_code, label_code = next(
        (refs for key, refs in PORTRAIT_CLASSES.items() if profile == PROFILES[key]),
        (0x8287 + delta, 49, 0x84AA + delta, 0x84CB + delta),
    )
    groups = [(char, b"CCharDouble", char_code, count, tag), (tag, b"CTagObject", tag_code, 28, label)]
    groups += [
        (label, b"CEBLabelString", label_code + i, 5 if i == 3 else 1, label + 120) for i in range(4)
    ]
    for start, marker, value, count, stop in groups:
        if not b.startswith(marker, start + 6):
            raise ValueError("模板类表偏移不匹配")
        old = struct.pack("<H", value)
        if b.count(old, start, stop) != count:
            raise ValueError(f"模板序列化引用计数不匹配 {marker}")
        pos = start
        for _ in range(count):
            i = b.index(old, pos, stop)
            yield i, i + 2, struct.pack("<H", value + added)
            pos = i + 2


def decode_control(r, draw_ref):
    if r[:2] == bytes((draw_ref, 128)):
        # Public drawing.read expects the 6.09 class ordinal, never write it to 6.10.
        return drawing.read(b"\x11" + r[1:])
    obj = source_view.control(r)
    fields = n.fields(r)
    if r[2] in (23, 25):
        obj["text1"] = fields[15 if r[2] == 23 else 14][2]
    return obj


def part(b, profile, o, ident):
    _, _, label, size, nav, char, _, _, draw_ref = profile
    kind = o["kind"]
    if kind in drawing.KINDS:
        start = char + (21430 if kind == "直线" else 22279)
        record = drawing.write(b[start : start + 192], o, ident)
        check = decode_control(record, draw_ref)
        if check["kind"] != kind or check["drawing"] != o["drawing"] or check["rect"] != o["rect"]:
            raise ValueError("图元回读失败")
        return record
    donors = {
        "文本": (label, size),
        "换页": (nav, 896),
        "数显": (char - (388545 if profile == PROFILES["480x800"] else 501152), 905),
        "数值输入": (char + 206552, 952),
        "指示灯": (char + 18438, 997),
        "位按钮": (char + 29297, 990),
    }
    a, length = n.donor(donors, kind)
    src = b[a : a + length]
    if not src.startswith(b"\x01\x80") or not b.startswith(b"\x01\x80", a + length):
        raise ValueError("原型边界不匹配 " + kind)
    kwargs = {
        k: o[k]
        for k in ("target", "address", "device", "area", "decimals", "limits", "dataType", "displayDigits")
        if k in o
    }
    record = n.control(src, ident, o["rect"], o.get("text", ""), kind=kind, **kwargs)
    if kind in ("指示灯", *typed_controls.BIT_ACTIONS):
        fs = n.fields(record)
        k = 13 if kind == "指示灯" else 12
        record = n.splice(
            record, [(*fs[k][:2], n.string(o["text"])), (*fs[k + 2][:2], n.string(o["text1"]))]
        )
    record = layout.restyle(n, record, o)
    if kind == "数值输入" and profile[1] == 6099844:
        # These portrait templates have no System Flat NumPad. Bind their
        # stock integer window exactly as the cMT properties dialog does.
        fs = n.fields(record)
        address = fs[6][1] + 14
        mode = fs[22][1]
        fmt = fs[11][1]
        if record[fmt : fmt + 2] != b"\x06\x00" or record[fmt + 3] != 0:
            raise ValueError("竖屏输入只适配无小数的 16 位无符号整数")
        if record[address : address + 2] != n.P(200)[:2] or record[mode : mode + 4] != b"\x0e\0\x02\0":
            raise ValueError("竖屏数字键盘设置与模板不符")
        record = n.splice(
            record, [(address, address + 2, struct.pack("<H", 59)), (mode + 4, mode + 5, b"\1")]
        )
    if kind == "文本" and profile[1] == 6099844:
        # The portrait donor is a slanted warning. Use regular labels on
        # newly built portrait screens. Project-to-project transfers retain
        # all original label attributes.
        flag = n.fields(record)[13][1] + 14
        if record[flag] == 2:
            record = n.splice(record, [(flag, flag + 1, b"\0")])
    if "address" in o:
        typed_controls.read_binding(record, o)
    check = decode_control(record, draw_ref)
    for field in ("kind", "rect", "text", "text1", "area", "address", "target", "limits", "dataType"):
        if field in o and check.get(field) != o[field]:
            raise ValueError(f"{kind} {field} 回读不一致")
    return record


def render(home, canvas, pages):
    raw, profile = template(home, canvas)
    head, b = n.decode(raw)
    start = profile[1]
    mark = n.string("WINDOW_010")
    at = start + len(mark)
    header = b[at : at + 49]
    descriptor = b[at + 53 : at + 627]
    end = at + 627 + 4 * (len(pages) - 1)
    if (
        not 1 <= len(pages) <= 40
        or not b.startswith(mark + n.P(*canvas), start)
        or b[at + 49 : at + 53] != n.P(1)
        or not descriptor.startswith(b"\x01\x80\x2d")
        or any(b[at + 627 : end])
    ):
        raise ValueError("起始窗口、分辨率或空槽不匹配")
    sections, index = [], []
    number_source = None
    added = len(pages) - 1
    for j, pg in enumerate(pages):
        if pg["id"] != 10 + j:
            raise ValueError("生成 cMT 时窗口号须自 10 连续编号")
        h = bytearray(header)
        if j:
            h[24:40] = uuid.uuid5(uuid.NAMESPACE_URL, f"WEINTEK-MCP/{j}/{pg['title']}").bytes
        records, entries = [], []
        draw_count = 0
        for o in pg["objects"]:
            shape = o["kind"] in drawing.KINDS
            source = (b, profile)
            if profile == PROFILES["768x1024"] and o["kind"] == "数值输入":
                # The 768-wide factory template has no numeric input. The
                # 600-wide donor uses the same format and built-in keypad.
                if number_source is None:
                    raw_source, other = template(home, (600, 1024))
                    number_source = (n.decode(raw_source)[1], other)
                source = number_source
            record = part(*source, o, draw_count if shape else len(records) - draw_count)
            draw_count += int(shape)
            records.append(record)
            entries.append([len(record), n.digest(record)])
        added += len(records)
        sections.append(
            n.P(1) * int(j > 0)
            + n.string(pg["title"])
            + h
            + n.P(1 + len(records))
            + descriptor
            + b"".join(records)
        )
        index.append({"title": pg["title"], "records": entries})
    body = n.splice(b, [(start, end, b"".join(sections)), *class_edits(b, profile, added)])
    out = n.encode(head, body)
    if n.decode(out)[1] != body:
        raise ValueError("cMT 容器回读失败")
    return out, dict(
        schema=SCHEMA, sourceSha256=n.digest(out), factorySha256=profile[0], canvas=canvas, pages=index
    )


def inspect(raw, index):
    canvas = index["canvas"]
    profile = PROFILES["%dx%d" % tuple(canvas)]
    if (
        index["schema"] != SCHEMA
        or n.digest(raw) != index["sourceSha256"]
        or profile[0] != index["factorySha256"]
        or not 1 <= len(index["pages"]) <= 40
    ):
        raise ValueError("成品与索引不匹配，禁止将旧索引用于另存工程")
    _, body = n.decode(raw)
    pos = profile[1] - 4
    pages = []
    for j, pg in enumerate(index["pages"]):
        name = n.string(pg["title"])
        if not body.startswith(n.P(1) + name + n.P(*canvas), pos):
            raise ValueError("窗口地址或标题不匹配")
        pos += 4 + len(name) + 49
        if not body.startswith(n.P(len(pg["records"]) + 1) + b"\x01\x80\x2d", pos):
            raise ValueError("控件数不匹配")
        pos += 4 + 574
        objects = []
        for size, sha in pg["records"]:
            if type(size) is not int or not 4 <= size <= 20000:
                raise ValueError("记录长度无效")
            record = body[pos : pos + size]
            if n.digest(record) != sha:
                raise ValueError("控件与索引不匹配")
            objects.append(decode_control(record, profile[8]))
            pos += size
        pages.append(dict(id=10 + j, title=pg["title"], objects=objects))
    return dict(canvas=canvas, pages=pages)
