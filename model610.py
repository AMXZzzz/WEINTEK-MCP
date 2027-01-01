"""Model-specific project conversion for tested EasyBuilder Pro 6.10 profiles."""

import struct
from pathlib import Path
from portable_weintek import native, alarm_native, macro_native, trends
import uac610
import project610 as project

MT = (98, (0, 0), "MT8102iE / MT8106iE / MT8106iE (V2)")
CMT = (190, (1024, 768), "cMT2105X")


CMT3072 = (77, (1024, 768), "cMT3072")
MT_IP = (44, (0, 0), "MT8102iP")
MT_800 = (96, (0, 0), "MT8071iE / MT8072iE / MT8072iE (V2) / MT8101iE")
MT_800_CLASSIC = (90, (0, 0), "MT8070iE / MT8100iE")
EMT_800 = (52, (0, 0), "eMT3070")
MT_768 = (94, (0, 0), "MT8121iE / MT8150iE")
CMT_800 = (72, (1024, 768), "cMT3071")
CMT_768 = (71, (1024, 768), "cMT3151")
PAIRS = {
    (480, 800): ((MT_800, EMT_800), (CMT_800,)),
    (600, 1024): ((MT,), (CMT3072,)),
    (768, 1024): ((MT_768,), (CMT_768,)),
    (1024, 600): ((MT, MT_IP), (CMT, CMT3072)),
    (800, 480): ((MT_800, MT_800_CLASSIC), (CMT_800,)),
    (1024, 768): ((MT_768,), (CMT_768,)),
}
MODELS = {row[0]: row for pair in PAIRS.values() for group in pair for row in group}
NAMES = {name: code for code, (_, _, names) in MODELS.items() for name in names.split(" / ")}
# Limits displayed by the 6.10.02.421s data sampling dialog for these two models.
SAMPLE_LIMIT = {CMT_800[0]: 40, MT_800_CLASSIC[0]: 256}


def model_offset(body):
    # Local settings before the model include variable-length text.
    signature = bytes.fromhex("fa010000")
    trailer = bytes.fromhex("00001000")
    positions = [
        i - 4
        for i in range(14, min(8192, len(body) - len(trailer)))
        if body.startswith(trailer, i)
        and body[i - 8 : i - 4] == signature
        and body[i + 4 : i + 10] in (bytes(6), b"\x01" + bytes(5))
    ]
    if len(positions) != 1:
        raise ValueError("无法唯一确定系统机型字段")
    return positions[0]


def profile(body, headers, to_cmt, target_model=None):
    if len(headers) < 2 or headers[1].size not in PAIRS:
        raise ValueError("整工程换型当前适配同尺寸的 800×480、1024×600、1024×768 工程及对应竖屏")
    canvas = headers[1].size
    mt, cmt = PAIRS[canvas]
    sources, targets = (mt, cmt) if to_cmt else (cmt, mt)
    monitor = headers[0].title == "Monitor Mode"
    code = struct.unpack_from("<I", body, model_offset(body))[0]
    if code not in {row[0] for row in sources}:
        raise ValueError(f"机型 {code} 与文件扩展名或分辨率不符，或尚未适配")
    old = MODELS[code]
    portrait = canvas[0] < canvas[1]
    if portrait and not to_cmt:
        old = code, (768, 1004), old[2]
    if body[10:14] != struct.pack("<HH", *old[1]):
        raise ValueError("未适配的机型默认画布参数")
    new = CMT3072 if to_cmt and monitor and canvas == (1024, 600) else targets[0]
    if target_model is not None:
        if target_model not in {row[0] for row in targets}:
            raise ValueError("请选择相同分辨率的目标机型：" + "、".join(row[2] for row in targets))
        new = MODELS[target_model]
    if portrait and to_cmt:
        new = new[0], (768, 1004), new[2]
    return old, new, monitor


def table_counts(body):
    """Read declared counts without exposing tag names, macro bodies or connection details."""

    def count(marker):
        if marker not in body:
            return 0
        if body.count(marker) != 1 or body.index(marker) < 2:
            raise ValueError("表标记不唯一")
        return struct.unpack_from("<H", body, body.index(marker) - 2)[0]

    marker = b"\xff\xff\x01\x00\x13\x00CEBRecipeContainerS"
    if body.count(marker) != 1:
        raise ValueError("无法识别配方容器")
    rec = body.index(marker) + len(marker)
    return dict(
        devices=project.device_count(body),
        alarms=count(alarm_native.EVENT),
        sampling=count(trends.DATA),
        macros=count(macro_native.MACRO_TAG),
        recipes=struct.unpack_from("<I", body, rec + 2)[0],
    )


def table_regions(body):
    """Compare whole saved blocks, including macro flags the text parser does not handle."""
    device = native.string("Local HMI") + b"\xff\x00"
    start = body.index(device) - 2
    recipe = body.index(b"CEBRecipeContainerS", start)
    # The tag table contains platform-specific UAC types. Configuration
    # before it and alarm/sampling/macro records after it are byte-stable.
    boundary = body.find(b"\xff\xff\x01\x00\x0a\x00CTagObject", recipe)
    spans = [
        body.index(tag) - 2
        for tag in (trends.DATA, alarm_native.EVENT, macro_native.MACRO_TAG)
        if tag in body
    ]
    events = min(spans, default=len(body))
    if not start < recipe < events:
        raise ValueError("工程配置与设备表顺序异常")
    return body[start : boundary if boundary >= 0 else events], body[events:]


def sampling_rows(body):
    """Read only channel counts and configured periods, never addresses or labels.

    A cMT save can add a channel descriptor even when no address changes.
    Keep such a rewrite visible in the raw block comparison. If the layout is
    unknown leave the entire summary unavailable rather than guessing offsets.
    """
    if trends.DATA not in body:
        return []
    try:
        start = body.index(trends.DATA)
        count = struct.unpack_from("<H", body, start - 2)[0]
        if not 1 <= count <= 256:
            return None
        pos = start + len(trends.DATA)
        result = []
        log_ref = fmt_ref = None
        for group in range(count):
            if group:
                ref = struct.unpack_from("<H", body, pos)[0]
                if not 0x8000 <= ref < 0xFFFF or log_ref not in (None, ref):
                    return None
                log_ref = ref
                pos += 2
            pos += 1
            for pad in (0, 0, 0, 0, 1, 12, 12, 12):
                pos = project.string_end(body, pos + pad)
            ms = struct.unpack_from("<I", body, pos + 16)[0]
            pos += 32
            for _ in range(5):
                pos = project.string_end(body, pos)
            # Sampling control stores three length-prefixed byte strings
            # (device, address, label). Their lengths depend on tag binding.
            if body[pos] not in (0, 1):
                return None
            pos += 1
            for j in range(3):
                size = struct.unpack_from("<H", body, pos)[0]
                pos += 2 + size + int(j < 2)
            if not body.startswith(b"\x00\x00\x02", pos):
                return None
            pos += 3
            descriptor = body[pos : pos + 3]
            channel_meta = None
            if descriptor == b"\x01\0\x20":
                pos += 3
            elif descriptor == b"\x02\0\x20":
                channel_meta = struct.unpack_from("<I", body, pos + 3)[0]
                if not 1 <= channel_meta <= 1024:
                    return None
                pos += 7 + 11 * channel_meta
            else:
                return None
            channels = struct.unpack_from("<H", body, pos)[0]
            if not 1 <= channels <= 1024 or channel_meta not in (None, channels):
                return None
            pos += 2
            for channel in range(channels):
                if group == channel == 0:
                    if not body.startswith(trends.FORMAT, pos):
                        return None
                    pos += len(trends.FORMAT)
                else:
                    ref = struct.unpack_from("<H", body, pos)[0]
                    if not 0x8000 <= ref < 0xFFFF or fmt_ref not in (None, ref):
                        return None
                    fmt_ref = ref
                    pos += 2
                if body[pos] != 2:
                    return None
                pos = project.string_end(body, pos + 1) + 3
                if pos > len(body):
                    return None
            result.append(dict(group=group + 1, channels=channels, periodMs=ms))
        if alarm_native.EVENT in body and pos != body.index(alarm_native.EVENT) - 2:
            return None
        return result
    except (ValueError, IndexError, struct.error):
        return None


def adapt(record, to_cmt, canvas, destinations):
    if record[0] != 1 or record[2] not in (29, 30, 33, 64):
        return record
    f = native.fields(record)
    data = bytearray(record)
    typ = record[2]
    if typ == 33:
        a = f[11][1]
        if data[a] == 2:
            target = struct.unpack_from("<H", data, a + 2)[0]
            if target not in destinations:
                raise ValueError(f"未找到弹窗 {target}")
            if to_cmt and data[a - 51] == 0:
                # cMT stores an explicit placement for MT's centered popup.
                w, h = destinations[target]
                data[a - 51] = 128
                data[a + 6 : a + 8] = struct.pack("<Hhh", 18, (canvas[0] - w) // 2, (canvas[1] - h) // 2)
            elif not to_cmt and data[a - 51] == 128 and data[a + 6 : a + 8] == b"\x12\0":
                data[a - 51] = 0
                data[a + 6 : a + 12] = bytes(2)
    elif typ == 29:
        pos = f[22][1]
        if data[pos : pos + 2] == b"\x0e\0":
            pos += 2
            if to_cmt and data[pos : pos + 2] == bytes(2):
                data[pos : pos + 2] = b"\x02\0\x01"
            elif not to_cmt and data[pos : pos + 3] == b"\x02\0\x01":
                data[pos : pos + 3] = bytes(2)
    elif typ == 30:
        pos = f[6][1] + 10
        if data[pos] == (4 if to_cmt else 100):
            data[pos] = 100 if to_cmt else 4
    else:
        # Drop-downs store the expanded height on MT and collapsed height on cMT.
        rect = f[15][0] - 63
        x, y, right, bottom = struct.unpack_from("<4i", data, rect)
        count = struct.unpack_from("<H", data, f[6][1] + 16)[0]
        # Style 2 is an expanded list, preserved by EBPro in both models.
        if len(f) == 15 + 2 * count and data[rect - 39] in (0, 2):
            return record
        if count != 4 or len(f) != 23 or not (0 <= x < right <= canvas[0] and 0 <= y < bottom <= canvas[1]):
            raise ValueError("需要核对下拉菜单的行数或坐标")
        font = data[f[16][1]]
        if font != 18 or data[rect - 39] != (3 if to_cmt else 7):
            raise ValueError("未适配的选单格式")
        data[rect - 121] = 0 if to_cmt else 1
        data[rect - 99] = 4 if to_cmt else 0
        data[rect - 39] = 7 if to_cmt else 3
        data[rect - 37] = int(to_cmt)
        struct.pack_into("<i", data, rect + 12, y + (37 if to_cmt else 132))
        for i in range(4):
            struct.pack_into("<i", data, f[16 + i * 2][1] + 5, y + ((6 if i < 3 else 18) if to_cmt else 54))
    return bytes(data)


def review_keypads(pages, headers):
    """Check existing portrait projects without replacing a user's keypad."""
    if project.system_anchor(headers) != 82:
        return []
    review = []
    for i, _, rows in pages:
        for j, r in enumerate(rows):
            if r[0] != 1 or r[2] != 29:
                continue
            fields = native.fields(r)
            key = struct.unpack_from("<H", r, fields[6][1] + 14)[0]
            if key == 200:
                review.append([i, j])
    return review


def convert(src, to_cmt):
    return convert_bytes(Path(src).read_bytes(), to_cmt)


VERSIONS = ("6.10.02.421", "6.10.02.392", "6.10.01.465")


def control_review(pages, headers, to_cmt):
    """Locate platform-sensitive controls without exposing names, addresses or text."""
    codes = {41: "趋势图", 46: "旧式仪表", 50: "事件显示", 70: "新版仪表"}
    rows = []
    for i, w, records in pages:
        for code, label in codes.items():
            indexes = [j for j, r in enumerate(records) if r[:2] == w.part_ref and r[2] == code]
            if indexes:
                rows.append(dict(window=i, type=code, control=label, objects=indexes))
    notes = []
    if to_cmt and headers[0].title == "Fast Selection" and headers[0].count > 1:
        notes.append("快速选择窗口含自定义元件。请在 cMT 上核对导航，避免把必要操作只放在快速选择窗口。")
    for code, message in (
        (41, "含趋势图，请检查取样组、通道、量程及历史曲线显示。"),
        (46, "含旧式仪表。EBPro 跨系列复制时会将类型 46 重建为 70，原记录回读不能验证仪表效果。"),
        (50, "有事件显示。cMT 可能改用历史模式并调整排序，须复核未保存事件的显示和优先级。"),
        (70, "含新版仪表。请核对 MT 的仪表刻度、读值和指针方向。"),
    ):
        if (code in (46, 50) and not to_cmt) or (code == 70 and to_cmt):
            continue
        ids = [row["window"] for row in rows if row["type"] == code]
        if ids:
            notes.append(f"窗口 {ids} " + message)
    return rows, notes


def inspect_source(raw, to_cmt, target_model=None):
    version = raw[8:30].decode("utf-16le")
    if version not in VERSIONS:
        raise ValueError("未适配该工程版本，请先用 EBPro 6.10.02.421 在副本上保存")
    head, b = native.decode(raw)
    headers = list(project.windows(b))
    if len(headers) < 2:
        raise ValueError("无法确认公共窗口及工程分辨率")
    code = struct.unpack_from("<I", b, model_offset(b))[0]
    pages = project.project_pages(b, headers)
    issues = []
    canvas = headers[0].size if headers[0].title == "Common Window" else headers[1].size
    if canvas not in PAIRS or code not in MODELS:
        # Reading a supported project layout does not imply there is a
        # matching physical model. Do not resize or replace its configuration.
        monitor = headers[0].title == "Monitor Mode"
        name = {70: "cMT-SVR-100", 76: "cMT-HDM"}.get(code) if not to_cmt else None
        old = MODELS.get(code, (code, None, name or f"ID {code}"))
        new = (None, None, None)
        width, height = canvas
        issues.append(f"机型 {old[2]} 的 {width}×{height} 画布没有已适配的整工程目标，只返回清点结果。")
    else:
        old, new, monitor = profile(b, headers, to_cmt, target_model)
    if new[0] and any(w.part_ref != b"\x01\x80" for w in headers):
        issues.append("工程使用其他元件类编号，当前仅支持清点。")
    if new[0] and project.system_anchor(headers) is None:
        issues.append(
            "自定义系统窗口布局仅支持清点。旧版升级样例换型后出现无法打开或编辑器异常退出，未生成工程。"
        )
    limit = SAMPLE_LIMIT.get(new[0])
    if limit and table_counts(b)["sampling"] > limit:
        issues.append(f"资料取样组数超出目标机型上限 {limit}，未生成工程。")
    if not to_cmt and not monitor:
        account = uac610.HMI + b"\x98\x02\0" + native.string("") + native.string("8950")
        if account in b[headers[-1].start :]:
            issues.append("账号使用私有 PLW 地址，但没有找到对应的 Monitor Mode 窗口，无法安全映射。")
    if issues:
        raise unsupported(raw, b, headers, pages, old, new, to_cmt, issues)
    return head, b, headers, pages, old, new, monitor


class UnsupportedLayout(ValueError):
    def __init__(self, inventory):
        self.inventory = inventory
        super().__init__("；".join(inventory["issues"]))


def unsupported(raw, b, headers, pages, old, new, to_cmt, issues, failed=()):
    controls, warnings = control_review(pages, headers, to_cmt)
    canvas = headers[0].size if headers[0].title == "Common Window" else headers[1].size
    return UnsupportedLayout(
        dict(
            ok=False,
            written=False,
            roundTripVerified=False,
            sourceVersion=raw[8:30].decode("utf-16le"),
            sourceSHA256=native.digest(raw),
            sourceModelId=old[0],
            sourceModel=old[2],
            targetModel=new[2],
            targetModelId=new[0],
            canvas=list(canvas),
            windows=[i for i, _, _ in pages],
            windowChecks=[
                dict(id=i, objects=len(rs), canvas=list(w.size), types=sorted({r[2] for r in rs}))
                for i, w, rs in pages
            ],
            objects=sum(len(rs) for _, _, rs in pages),
            reviewControls=controls,
            incompatibleControls=list(failed),
            warnings=warnings,
            samplingRows=sampling_rows(b),
            **table_counts(b),
            issues=issues,
        )
    )


def convert_bytes(raw, to_cmt, *, target_model=None):
    head, b, headers, pages, old, new, monitor = inspect_source(raw, to_cmt, target_model)
    canvas = headers[1].size
    sizes = {i: w.size for i, w, rs in pages}
    offset = model_offset(b)
    edits = [(10, 14, struct.pack("<HH", *new[1])), (offset, offset + 4, struct.pack("<I", new[0]))]
    issues, failed = [], []
    if monitor:
        try:
            edits.extend(uac610.plan(b, headers, to_cmt))
        except ValueError as error:
            issues.append(f"系统账号映射失败，{error}")
    changes = []
    for i, w, rs in pages:
        if not rs:
            continue
        at = b.index(rs[0], w.records - 194, w.records + len(rs[0]))
        for j, r in enumerate(rs):
            if not b.startswith(r, at):
                raise ValueError("元件位置不符")
            try:
                t = adapt(r, to_cmt, canvas, sizes)
                if adapt(t, not to_cmt, canvas, sizes) != r:
                    raise ValueError("自定义属性不能无损回转")
            except (ValueError, IndexError, struct.error) as error:
                reason = str(error) if isinstance(error, ValueError) else "记录字段长度未识别"
                failed.append(dict(window=i, object=j, type=r[2], reason=reason))
                at += len(r)
                continue
            if t != r:
                edits.append((at, at + len(r), t))
                changes.append([i, j, r[2]])
            at += len(r)
    if failed:
        issues.extend(
            f"窗口 {f['window']} 元件 {f['object']}（类型 {f['type']}），{f['reason']}" for f in failed[:10]
        )
        if len(failed) > 10:
            issues.append(f"其余 {len(failed) - 10} 个元件见 incompatibleControls。")
    if issues:
        raise unsupported(raw, b, headers, pages, old, new, to_cmt, issues, failed)
    updated = native.splice(b, edits)
    out = native.encode(head, updated)
    check = native.decode(out)[1]
    if (
        check != updated
        or table_counts(check) != table_counts(b)
        or table_regions(check) != table_regions(b)
    ):
        raise ValueError("容器或宏回读不匹配")
    after = project.project_pages(check, list(project.windows(check)))
    if [(i, w.title, w.size, len(rs)) for i, w, rs in pages] != [
        (i, w.title, w.size, len(rs)) for i, w, rs in after
    ]:
        raise ValueError("窗口回读不一致")
    return out, changes


def checklist(report):
    """Print only counts and public model names. Keep project data out of diagnostics."""
    r = report
    lines = [
        "# 工程转换核对清单",
        "",
        f"{r['sourceModel']} → {r['targetModel']}，{r['canvas'][0]} × {r['canvas'][1]}，源版本 {r['sourceVersion']}。",
        "",
        f"输出文件为 `{r['file']}`。已通过文件双向回读。请在 EasyBuilder Pro 编译副本并离线测试。",
        "",
        "## 配置",
        "",
        f"设备 {r['devices']} 个（含本机），报警 {r['alarms']} 条，宏 {r['macros']} 个，"
        f"配方表 {r['recipes']} 张，采样 {r['sampling']} 组。",
        "",
        "## 需要复核",
        "",
        *[f"- [ ] {msg}" for msg in r["warnings"]],
        "",
        "## 业务窗口",
        "",
        f"共 {len(r['windows'])} 个窗口，{r['objects']} 个元件，转换了 {len(r['adapted'])} 个元件的属性。",
        "",
        "| 窗口 | 元件数 | 属性已调整 | 按原样保留且待核对的类型码 |",
        "|---:|---:|---:|---|",
    ]
    if r.get("samplingRows"):
        k = lines.index("## 需要复核")
        lines[k:k] = [
            "## 资料取样",
            "",
            "| 组号 | 通道数 | 周期设定值（毫秒） |",
            "|---:|---:|---:|",
            *[f"| {row['group']} | {row['channels']} | {row['periodMs']} |" for row in r["samplingRows"]],
            "",
        ]
    for row in r["windowChecks"]:
        items = "、".join(map(str, row["reviewTypes"])) or "—"
        lines.append(f"| {row['id']} | {row['objects']} | {row['adapted']} | {items} |")
    if r.get("reviewControls"):
        lines.extend(
            [
                "",
                "## 跨系列元件复核",
                "",
                "| 窗口 | 元件 | 类型码 | 页内序号（从 0 开始） |",
                "|---:|---|---:|---|",
                *[
                    f"| {row['window']} | {row['control']} | {row['type']} | "
                    + "、".join(map(str, row["objects"]))
                    + " |"
                    for row in r["reviewControls"]
                ],
            ]
        )
    lines.extend(
        [
            "",
            "## 文件校验",
            "",
            f"- 源文件 SHA-256 `{r['sourceSHA256']}`",
            f"- 生成时 SHA-256 `{r['outputSHA256']}`",
            "- 编辑器另存会改变文件校验值，请保留初始输出以便对照。",
            "",
        ]
    )
    return "\n".join(lines)


def run(source, dest=None, target_model=None):
    """Preflight in memory. Publish a verified project only to a fresh directory."""
    from hashlib import sha256
    from tempfile import TemporaryDirectory
    import json

    src = Path(source)
    suffix = src.suffix.lower()
    if not src.is_absolute() or suffix not in (".emtp", ".cmtp"):
        raise ValueError("需要 EMTP 或 CMTP 文件绝对路径")
    target = Path(dest) if dest is not None else None
    if target is not None and (not target.is_absolute() or target.exists()):
        raise ValueError("目标必须是尚不存在的目录绝对路径")
    forward = suffix == ".emtp"
    raw = src.read_bytes()
    code = None
    if target_model is not None:
        if target_model not in NAMES:
            raise ValueError("不支持的目标机型")
        code = NAMES[target_model]
    try:
        out, changes = convert_bytes(raw, forward, target_model=code)
    except UnsupportedLayout as error:
        if target is not None:
            raise
        return error.inventory
    body = native.decode(raw)[1]
    headers = list(project.windows(body))
    old, new, monitor = profile(body, headers, forward, code)
    recovered, _ = convert_bytes(out, not forward, target_model=old[0])
    if native.decode(recovered) != native.decode(raw):
        raise ValueError("整工程双向回读不一致")
    pages = project.project_pages(body, headers)
    types = sorted({r[2] for _, _, rs in pages for r in rs})
    counts = table_counts(body)
    samples = sampling_rows(body)
    keypads = review_keypads(pages, headers)
    warnings = [
        "业务窗口见下方清单。系统及公共窗口除列明的地址转换外原样保留。",
        "宏、权限、通信、报警、配方和系统设置仍需在目标机型复核，工具未执行编译或实机测试。",
    ]
    if monitor:
        warnings.append(
            "内置账号窗口、联锁、标签及屏保的 PLW 与 LW 地址已换型。MT 使用本机共享数据，不支持多客户端隔离。"
        )
        if not forward:
            changed = [
                w.title for w in headers if w.title.endswith("(translucent)") and body[w.records - 495]
            ]
            if changed:
                warnings.append("MT 打开时将重置系统键盘透明度：" + "、".join(changed))
    controls, notes = control_review(pages, headers, forward)
    warnings.extend(notes)
    if keypads:
        affected = sorted({i for i, _ in keypads})
        warnings.append(
            f"竖屏窗口 {affected} 包含默认键盘设置，但缺少系统数字键盘窗口。cMT 上可能只选中数字。已保留原设置，请在数值输入属性核对弹出键盘。无小数的整数可选用已有的 59 号整数键盘。"
        )
    private = [
        i
        for i, _, rs in pages
        if any(any(prefix.encode("utf-16le") in r for prefix in ("PLW-", "PLW_Bit-", "PLB-")) for r in rs)
    ]
    if not forward and private:
        warnings.append(f"业务窗口 {private} 包含 cMT 私有地址标记，需在 MT 复核地址、冲突与多客户端语义。")
    if counts["macros"]:
        warnings.append(
            "已逐字节核对转换前后的宏表。编辑器再次保存可能改写宏记录，需核对目标平台的函数支持及行为。"
        )
        if forward:
            # Recognize literal local register references without exporting
            # any macro source. Dynamic addressing is outside this check.
            macro_data = body[body.index(macro_native.MACRO_TAG) :]
            if any(s.encode("utf-16le") in macro_data for s in (",LB,9061,", ",LW,9220,")):
                warnings.append(
                    "宏包含一般安全模式的登录或改密地址。威纶通 6.10.01 手册第 22.3.33 节将 LW-9220、LB-9061 "
                    "的 cMT 支持标为 N。离线模拟通过也需在目标机型及固件上单独确认登录、连续改密和断电保持。"
                )
    if counts["sampling"]:
        warnings.append(
            "资料取样按原表保留。周期为工程设定值，触发式取样不一定使用此值。请核对触发条件、历史文件和存储位置。"
        )
        if samples is None:
            warnings.append("资料取样明细布局未识别，仅核对表数量与原始数据。")
    if counts["devices"] > 1:
        warnings.append("已保留通信设备配置，请核对目标机型端口和驱动。未建立任何 PLC 连接。")
    unknown = sorted(set(types) - {4, 21, 23, 24, 25, 29, 30, 33, 64})
    if unknown:
        warnings.append(f"未验证的元件类型按原记录保留 {unknown}")
    name = "Screen.cmtp" if forward else "Screen.emtp"
    report = dict(
        ok=True,
        roundTripVerified=True,
        sourceVersion=raw[8:30].decode("utf-16le"),
        configurationReadback=True,
        canvas=list(headers[1].size),
        reverseTargetModel=old[2].split(" / ")[0],
        sourceModelId=old[0],
        targetModelId=new[0],
        written=target is not None,
        sourceModel=old[2],
        targetModel=new[2],
        sourceSHA256=sha256(raw).hexdigest(),
        outputSHA256=sha256(out).hexdigest(),
        file=name,
        windows=[i for i, _, _ in pages],
        objects=sum(len(rs) for _, _, rs in pages),
        windowChecks=[
            dict(
                id=i,
                objects=len(rs),
                adapted=sum(c[0] == i for c in changes),
                reviewTypes=sorted({r[2] for r in rs}.intersection(unknown)),
            )
            for i, _, rs in pages
        ],
        adapted=changes,
        reviewControls=controls,
        accountAddressMapping=monitor,
        reviewKeypads=keypads,
        **counts,
        recipesDetected=bool(counts["recipes"]),
        samplingDetected=bool(counts["sampling"]),
        samplingRows=samples,
        warnings=warnings,
    )
    if src.read_bytes() != raw:
        raise ValueError("转换期间源文件发生变化")
    if target is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as tmp:
            stage = Path(tmp) / "project"
            stage.mkdir()
            (stage / name).write_bytes(out)
            if (stage / name).read_bytes() != out:
                raise IOError("写入后回读不一致")
            (stage / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf8")
            (stage / "CHECK.md").write_text(checklist(report), "utf8")
            stage.rename(target)
    return report
