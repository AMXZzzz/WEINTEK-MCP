"""Offline screen interchange. Unknown behaviour is a blocker, never a default action."""

import base64
import hashlib
import html
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from portable_weintek import engine, layout, native, source_view

import local610
import project610

BIT = {"on": "置位", "off": "复位", "momentary": "点动", "toggle": "切换"}
SWITCH = {v: k for k, v in BIT.items()}
LOCAL = "Local HMI"
MT_SCHEMA = "weintek-mcp/mt-pages/1"


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8")


def check(condition, why):
    if not condition:
        raise ValueError(why)


def size(v):
    check(
        isinstance(v, list) and len(v) == 2 and all(type(i) is int and 1 <= i <= 8192 for i in v),
        "需要 [宽,高]，请提供正确的 source_canvas 或 target_canvas",
    )
    return v


def transform(box, src, dest):
    check(isinstance(box, list) and len(box) == 4 and all(type(i) is int for i in box), "坐标必须是整数")
    for rect, wh in [(box, src), ([round(x * dest[i % 2] / src[i % 2]) for i, x in enumerate(box)], dest)]:
        x, y, r, b = rect
        check(0 <= x < r <= wh[0] and 0 <= y < b <= wh[1], f"控件越界或缩放后尺寸为零 {rect}")
    return rect


def load_mt(doc):
    if isinstance(doc, list):
        doc = {"objects": doc}
    if isinstance(doc.get("canvas"), dict):
        canvas = doc["canvas"]  # eb_read_window's response
        doc = dict(
            canvas,
            sourceWindowId=(doc.get("project") or {}).get("windowId") or canvas.get("sourceWindowId", 10),
        )
    check(
        not any(
            doc.get(k) for k in ("macros", "alarms", "recipes", "devices", "sampling", "shared", "scripts")
        ),
        "MT 画面 JSON 含未适配的工程级配置",
    )
    if "objects" in doc:
        win = doc.get("sourceWindowId", 10)
        if win == 9999:
            win = 10  # synthetic clipboard source window
        doc = {"pages": [dict(doc, id=win, title=f"Window{win}")], "canvas": doc.get("canvas")}
    check(isinstance(doc.get("pages"), list) and 1 <= len(doc["pages"]) <= 40, "MT 需要 1~40 个画面")
    for pg in doc["pages"]:
        objs = pg["objects"]
        check(
            isinstance(objs, list)
            and pg.get("valid", True) is True
            and all(
                pg.get(k, len(objs)) == len(objs) for k in ("declaredObjectCount", "parsedObjectCount")
            ),
            "MT 剪贴板声明数量和解析数量不一致",
        )
    return doc


def call_codec(codec, *, pages=None, path=None):
    cmd = [str(codec)]
    if path:
        cmd.append(str(path))
    p = subprocess.run(
        cmd,
        input=None if path else json.dumps(pages, ensure_ascii=False),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    check(p.returncode == 0, p.stderr[:500] or "MT 编解码器失败")
    return [json.loads(line) for line in p.stdout.splitlines()]


def load_cmt(src, index, codec=None):
    if src.suffix.lower() == ".cmtp":
        path = Path(index) if index else src.with_name("layout-index.json")
        if index is None and not path.exists() and codec is not None:
            return project610.read_project(src, codec, call_codec)
        check(path.is_file(), "需与 CMTP 匹配的 layout-index.json。未对任意工程猜测元件。")
        idx = engine.load(path)
        if idx.get("schema") == local610.SCHEMA:
            return local610.inspect(src.read_bytes(), idx)
        view, spans, raw, _ = source_view.records(src, path)
        # Retain second state text, missing in the upstream summary.
        b = native.decode(raw)[1]
        for pg in view["pages"]:
            for o in pg["objects"]:
                at, count = spans[(pg["title"], o["key"])]
                rec = b[at : at + count]
                if rec[2] in (23, 25, 27):
                    o["text1"] = native.fields(rec)[15 if rec[2] == 23 else 14][2]
                    if rec[2] == 27:
                        o["feedbackSwitch"] = True
        return view
    check(src.suffix.lower() == ".json", "cMT 只接受配套索引的 CMTP 或 weintek-project-assembly/1 JSON")
    q = engine.load(src)
    prof = engine.profiles()[q["母版"]]
    pages, net, tables, ops = engine.plan(q, prof)
    return dict(
        canvas=prof["canvas"],
        pages=pages,
        devices=net,
        recipes=tables,
        macros=ops.macros,
        alarms=ops.alarms,
        sampling=ops.sampling,
        shared=q.get("共用配置"),
        artwork=q.get("原生图库"),
        tags=q.get("地址标签"),
    )


def validate_address(device, area, addr, writable):
    check(device == LOCAL and area in ("LB", "LW"), "仅支持 Local HMI 的 LB / LW，不能猜测 PLC 映射")
    check(type(addr) in (int, str) and re.fullmatch(r"[0-9]{1,4}", str(addr)), "地址必须是整数")
    a = int(addr)
    check(
        0 <= a <= 7999 or (not writable and area == "LW" and a in (9017, 9018, 9019)),
        "保留区或未知系统地址，禁止迁移",
    )
    return a


def mt_style(o, warn):
    style = {}
    if o.get("hideButtonImage"):
        check(o["type"] == "func_key" and o["hideButtonImage"] is True, "仅换页键支持隐藏原生底图")
        style["按钮底图"] = "无"
    for key, field in (("font", "字体"), ("fontSize", "字号"), ("textColor", "文字色")):
        if o.get(key) is not None:
            style[field] = o[key]
    if o.get("align") == "center" and o["type"] in ("text", "func_key"):
        style["文字对齐"] = "居中"
    elif o.get("align") not in (None, "left"):
        warn("文字对齐由目标模板决定")
    if any(o.get(k) for k in ("fillColor", "borderColor", "fillColor1", "borderColor1", "textColor1")):
        warn("非矩形控件底色、边框与第二状态配色取决于目标模板")
    return layout.style(style)


def to_cmt(o, rect, ids, warn):
    kind = o["type"]
    allowed = set(
        (
            "index type x y w h description text text1 font fontSize align hideButtonImage fillColor borderColor "
            "fillColor1 borderColor1 textColor textColor1 device addrType address readOnly digits decimals "
            "dataFormat devMin devMax scaleMin scaleMax scaleMode dynamicLimit switchMode funcMode targetWindow"
        ).split()
    )
    check(
        not any(
            o.get(k)
            for k in (
                "securityClass",
                "enableCondition",
                "enableAddress",
                "hideWhenNoAuth",
                "popupWhenNoAuth",
                "holdTimeSec",
                "dynamicLimit",
                "scaleMode",
                "separateWriteAddr",
                "writeAddress",
                "writeDevice",
                "writeAddrType",
                "template",
                "macro",
                "interlock",
                "password",
            )
        ),
        "权限、互锁、长按、缩放、动态限值、自定义模板或读写分离不能省略",
    )
    extra = [k for k, v in o.items() if k not in allowed and v is not None and v is not False]
    check(not extra, "未适配的元件属性 " + ",".join(extra))
    if kind == "rect":
        d = dict(
            fill=o.get("fillColor"),
            stroke=o.get("borderColor"),
            up=False,
            width=int(bool(o.get("borderColor"))),
        )
        for k in ("fill", "stroke"):
            if d[k]:
                check(re.fullmatch("#[0-9a-fA-F]{6}", d[k]), "无效 RGB")
                d[k] = d[k].lower()
        check(d["fill"] or d["stroke"], "矩形至少需要填充或边框")
        return dict(kind="矩形", rect=rect, drawing=d)
    part = dict(rect=rect, style=mt_style(o, warn))
    if kind == "text":
        return dict(**part, kind="文本", text=engine.text(o["text"], 100))
    if kind == "func_key":
        check(
            o.get("funcMode") == "change"
            and type(o.get("targetWindow")) is int
            and o.get("targetWindow") in ids,
            "只允许换到已包含的基本窗口",
        )
        return dict(**part, kind="换页", text=engine.text(o["text"], 52), target=ids[o["targetWindow"]])
    check(kind in ("bit_lamp", "set_bit", "numeric"), f"不支持的 MT 元件 {kind}")
    bit = kind != "numeric"
    area = "LB" if bit else "LW"
    check(o.get("addrType") == area, "元件寄存区必须为 " + area)
    write = kind == "set_bit" or (kind == "numeric" and not o.get("readOnly"))
    addr = validate_address(o.get("device"), area, o.get("address"), write)
    part.update(device=LOCAL, area=area, address=addr, dataType="BOOL" if bit else "UINT16")
    if bit:
        if write:
            check(o.get("switchMode") in BIT, "位动作必须明确")
        action = BIT[o["switchMode"]] if write else "指示灯"
        text = o.get("text") or (action if write else "OFF")
        return dict(
            **part,
            kind=action,
            text=engine.text(text, 52),
            text1=engine.text(o.get("text1") or (text if write or o.get("text") else "ON"), 52),
        )
    check(
        type(o.get("readOnly")) is bool and o.get("dataFormat", "16-bit Unsigned") == "16-bit Unsigned",
        "只支持明确读写方向的 16 位无符号数值",
    )
    digits, dp = o.get("digits", 4), o.get("decimals", 0)
    check(
        type(digits) is int and 1 <= digits <= 5 and type(dp) is int and 0 <= dp <= 6,
        "数值位数超出支持范围",
    )
    part.update(kind="数值输入" if write else "数显", decimals=dp)
    if write:
        lo, hi = o.get("devMin"), o.get("devMax")
        check(
            all(type(v) in (int, float) and int(v) == v for v in (lo, hi)) and 0 <= lo < hi <= 65535,
            "数值输入必须显式指定有效的 devMin 和 devMax",
        )
        part["limits"] = [int(lo), int(hi)]
    if not write and dp == 0:
        part["displayDigits"] = digits
    elif digits != 5:
        warn("目标数值整数位扩展至 5 位")
    return part


def to_mt(o, rect, ids, warn):
    kind = o["kind"]
    check(
        not any(
            o.get(k)
            for k in (
                "condition",
                "engineering",
                "alarm",
                "feedbackSwitch",
                "macro",
                "securityClass",
                "enableCondition",
                "holdTimeSec",
                "dynamicLimit",
                "separateWriteAddr",
                "writeAddress",
            )
        ),
        "权限、状态反馈、互锁、报警或缩放未适配",
    )
    left, t, r, b = rect
    mt = dict(x=left, y=t, w=r - left, h=b - t)
    if kind == "直线":
        warn("省略纯装饰直线，MT 后端没有直线元件")
        return None
    if kind == "矩形":
        d = o["drawing"]
        check(d.get("fill"), "无填充矩形不能安全替换为实心矩形")
        if d.get("width", 0) > 1:
            warn("矩形边框宽度使用 MT 模板默认值")
        return dict(**mt, type="rect", fillColor=d["fill"], borderColor=d.get("stroke") or d["fill"])
    s = o.get("style", {})
    fonts = o.get("fonts", [])
    if fonts:
        f = fonts[0]
        mt.update(font=f["family"], fontSize=f["size"], textColor=f["color"])
        if len(fonts) > 1:
            mt["textColor1"] = fonts[1]["color"]
    for k, prop in (("字体", "font"), ("字号", "fontSize"), ("文字色", "textColor")):
        if k in s:
            mt[prop] = s[k]
    mt["align"] = {"居中": "center", "右对齐": "right"}.get(
        s.get("文字对齐"), "left" if kind == "文本" else "center"
    )
    if kind == "文本":
        return dict(**mt, type="text", text=o["text"])
    if kind == "换页":
        check(o["target"] in ids, "缺少目标画面")
        return dict(**mt, type="func_key", text=o["text"], funcMode="change", targetWindow=ids[o["target"]])
    check(kind in ("数显", "数值输入", "指示灯", *SWITCH), "不支持的 cMT 元件 " + kind)
    write = kind in ("数值输入", *SWITCH)
    bit = kind not in ("数显", "数值输入")
    check(
        o["dataType"] == ("BOOL" if bit else "UINT16") and o["area"] == ("LB" if bit else "LW"),
        "仅支持 BOOL/LB、UINT16/LW",
    )
    check(o.get("writable", write) == write and not (write and o.get("access") == "只读"), "读写权限冲突")
    addr = validate_address(o["device"], o["area"], o["address"], write)
    if addr > 7999:
        warn("保留只读时钟字 LW9017~9019，需核对目标机型")
    mt.update(device=LOCAL, addrType=o["area"], address=str(addr))
    if bit:
        if write:
            mt["switchMode"] = SWITCH[kind]
        text = o.get("text") or (kind if write else "OFF")
        text1 = o.get("text1") or (text if write else "ON")
        if write and text != text1:
            warn("MT 置位键的第二状态文字需在编辑器中复核")
        return dict(**mt, type="set_bit" if write else "bit_lamp", text=text, text1=text1)
    if write:
        lo, hi = o["limits"]
        check(0 <= lo < hi <= 65535 and int(lo) == lo and int(hi) == hi, "输入上下限无效")
        mt.update(devMin=int(lo), devMax=int(hi))
    return dict(
        **mt,
        type="numeric",
        readOnly=not write,
        digits=o.get("digits", o.get("displayDigits", 5)),
        decimals=o.get("decimals", 0),
    )


def plan(source, src, dest, forward):
    warnings = Counter()
    errors = []
    pages = []
    raw = source["pages"]
    check(1 <= len(raw) <= (40 if forward else 100), "窗口数量超出适配范围")
    ids = {pg["id"]: 10 + j if forward else pg["id"] for j, pg in enumerate(raw)}
    check(len(ids) == len(raw) and all(type(x) is int and 0 <= x <= 9999 for x in ids), "窗口号重复或无效")
    if src != dest:
        warnings["按横纵比例缩放坐标，字体不缩放，请复核布局"] = 1
    if any(k != v for k, v in ids.items()):
        warnings["窗口号已重新映射，换页目标同步更新"] = 1
    for k in ("devices", "recipes", "macros", "alarms", "sampling", "shared", "tags", "artwork"):
        if source.get(k):
            errors.append(dict(section=k, reason="工程级配置未适配"))
    titles = set()
    for pg in raw:
        title = pg.get("title") or f"Window{pg['id']}"
        check(
            isinstance(title, str)
            and title.strip()
            and len(title.encode("utf-8")) < 60
            and title.isprintable()
            and title not in titles,
            "窗口标题过长、重复或无效",
        )
        titles.add(title)
        out = []
        check(
            isinstance(pg["objects"], list) and 1 <= len(pg["objects"]) <= 2000,
            "空画面或单页超过 2000 个元件",
        )
        for i, o in enumerate(pg["objects"]):
            try:

                def warn(text):
                    warnings[text] += 1

                box = [o["x"], o["y"], o["x"] + o["w"], o["y"] + o["h"]] if forward else o["rect"]
                mapped = (to_cmt if forward else to_mt)(o, transform(box, src, dest), ids, warn)
                if mapped is not None:
                    out.append(mapped)
            except (KeyError, ValueError, TypeError, OverflowError) as e:
                errors.append(dict(window=pg["id"], item=i, reason=str(e)))
        if not out:
            errors.append(dict(window=pg["id"], reason="没有可迁移元件"))
        pages.append(dict(title=title, id=ids[pg["id"]], objects=out))
    if forward and "%dx%d" % tuple(dest) not in local610.PROFILES:
        errors.append(
            dict(reason="未适配的目标画布，请指定 target_canvas", choices=list(local610.PROFILES))
        )
    return pages, dict(
        sourceCanvas=src,
        targetCanvas=dest,
        windowMap=ids,
        inputObjects=sum(len(p["objects"]) for p in raw),
        mappedObjects=sum(len(p["objects"]) for p in pages),
        warnings=dict(warnings),
        blocked=len(errors),
        issues=errors,
    )


def validate_mt(page, parsed):
    objs = page["objects"]
    check(
        parsed.get("valid")
        and len(objs)
        == parsed["declaredObjectCount"]
        == parsed["parsedObjectCount"]
        == len(parsed["objects"]),
        f"窗口 {page['id']} MT 原生元件数量回读不符",
    )
    for i, (spec, actual) in enumerate(zip(objs, parsed["objects"], strict=True)):
        fields = [
            "type",
            "device",
            "addrType",
            "address",
            "readOnly",
            "switchMode",
            "funcMode",
            "targetWindow",
            "digits",
            "decimals",
            "devMin",
            "devMax",
        ]
        if spec["type"] != "text":
            fields.extend(["x", "y", "w", "h"])
        if spec["type"] in ("text", "func_key", "bit_lamp", "set_bit"):
            fields.append("text")
        if spec["type"] in ("set_bit", "bit_lamp") and spec.get("text1") != spec.get("text"):
            fields.append("text1")
        if spec["type"] == "numeric":
            check(actual["dataFormat"] == "16-bit Unsigned", "MT 数值类型回读错误")
        for k in fields:
            if k in spec:
                check(
                    spec[k] == actual.get(k),
                    f"窗口 {page['id']} 元件 {i} {k} 回读不符 {spec[k]} / {actual.get(k)}",
                )


def export_mt(folder, codec, pages, canvas):
    streams = call_codec(codec, pages=[pg["objects"] for pg in pages])
    save(folder / "mt.json", dict(schema=MT_SCHEMA, canvas=canvas, pages=pages))
    for pg, item in zip(pages, streams, strict=True):
        validate_mt(pg, item["parsed"])
        stem = folder / f"window-{pg['id']}"
        save(stem.with_suffix(".json"), pg["objects"])
        stem.with_suffix(".bin").write_bytes(base64.b64decode(item["bytes"], validate=True))


def preview(folder, canvas, pages, forward):
    def e(s):
        return html.escape(str(s), quote=True)

    w, h = canvas
    out = [
        '<!doctype html><html lang="zh"><meta charset="utf-8"><title>画面迁移核对</title>',
        "<style>body{font-family:Microsoft YaHei,sans-serif;background:#132531;color:#e7f6f5;margin:4% auto;width:92%;max-width:1400px}svg{background:white;width:100%}a{color:#81e2ca;margin-right:20px}text{font-family:Microsoft YaHei,sans-serif}p{color:#b3c8d2}</style>",
        "<h1>画面迁移核对</h1><p>仅示意位置、文字与绑定。移到控件上可查看属性。颜色与实际 EBPro 显示可能有差异。此页不会读写设备。</p>",
    ]
    for pg in pages:
        out.append(f'<a href="#w{pg["id"]}">{e(pg["title"])}</a>')
    for pg in pages:
        out.append(f'<h2 id="w{pg["id"]}">{pg["id"]} · {e(pg["title"])}</h2><svg viewBox="0 0 {w} {h}">')
        for o in pg["objects"]:
            if forward:
                x, y, r, b = o["rect"]
                kind = o["kind"]
                bg = o.get("drawing", {}).get("fill")
            else:
                x, y = o["x"], o["y"]
                r, b = x + o["w"], y + o["h"]
                kind = o["type"]
                bg = o.get("fillColor")
            if kind in ("rect", "矩形"):
                out.append(
                    f'<rect x="{x}" y="{y}" width="{r - x}" height="{b - y}" fill="{e(bg or "none")}"/>'
                )
                continue
            addr = str(o.get("area", o.get("addrType", ""))) + str(o.get("address", ""))
            title = (
                kind
                + " "
                + addr
                + " "
                + str(o.get("switchMode", ""))
                + " "
                + str(o.get("target", o.get("targetWindow", "")))
            )
            label = o.get("text") or addr or kind
            out.append(
                f'<g><title>{e(title)}</title><rect x="{x}" y="{y}" width="{r - x}" height="{b - y}" fill="#ecf5fa" stroke="#94acb7"/>'
            )
            fs = max(5, min(23, (b - y) * 0.62, (r - x) / max(len(label), 1)))
            out.append(
                f'<text fill="#133c4d" x="{(x + r) / 2}" y="{(y + b) / 2}" font-size="{fs}" text-anchor="middle" dominant-baseline="central">{e(label)}</text></g>'
            )
        out.append("</svg>")
    (folder / "preview.html").write_text("\n".join(out) + "</html>", encoding="utf-8")


def run(args, home, codec):
    src = Path(args["source"]).resolve(strict=True)
    check(src.is_file(), "源路径必须为文件")
    direction = args["direction"]
    check(direction in ("mt_to_cmt", "cmt_to_mt"), "未知转换方向")
    forward = direction == "mt_to_cmt"
    direct = args.get("native_project", False)
    check(type(direct) is bool, "native_project 须为布尔值")
    if direct:
        check(src.suffix.lower() == (".emtp" if forward else ".cmtp"), "需要与方向相符的工程文件")
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    if forward and src.suffix.lower() == ".emtp":
        doc = project610.read_project(src, codec, call_codec)
    elif forward:
        check(
            src.suffix.lower() in (".json", ".bin"),
            "MT 画面输入支持 EMTP、JSON、BIN",
        )
        doc = load_mt(engine.load(src) if src.suffix.lower() == ".json" else call_codec(codec, path=src)[0])
    else:
        doc = load_cmt(src, args.get("index"), codec)
        if direct and "nativeWindows" not in doc:
            native_doc = project610.read_project(src, codec, call_codec)
            for key in ("devices", "recipes", "macros", "alarms", "sampling", "shared", "tags", "artwork"):
                if doc.get(key):
                    native_doc[key] = True
            doc = native_doc
    src_size = size(doc.get("canvas") or args.get("source_canvas"))
    check(args.get("source_canvas", src_size) == src_size, "指定源尺寸与文件不一致")
    dest_size = size(args.get("target_canvas", src_size))
    pages, info = plan(doc, src_size, dest_size, forward)
    if direct:
        check(src_size == dest_size, "原生移植只支持相同分辨率，缩放请使用画面转换")
        template = project610.target_template(home, dest_size, forward)
        if any(k != v for k, v in info["windowMap"].items()):
            info["warnings"].pop("窗口号已重新映射，换页目标同步更新", None)
            info["windowMap"] = {k: k for k in info["windowMap"]}
        info["nativeProject"] = True
        info["templateSha256"] = hashlib.sha256(template.read_bytes()).hexdigest()
    if "nativeWindows" in doc:
        info.update(nativeWindows=doc["nativeWindows"], sourceReader="native-windows")
        info["warnings"]["读取业务窗口 10–49，不复制系统窗口及工程级配置"] = 1
    if forward and not info["blocked"]:
        try:
            local610.template(home, dest_size)
        except (ValueError, OSError) as ex:
            info["issues"].append(dict(reason=str(ex)))
            info["blocked"] += 1
    info.update(
        ok=not info["blocked"],
        direction=direction,
        sourceSha256=digest,
        deviceActions=False,
        outputKind="CMTP" if forward else ("EMTP" if direct else "MT JSON + EBClipboardObject"),
        notice="仅画面。字体、状态图、颜色、布局及安全逻辑须在目标机型离线核对。未编译、未下载。",
    )
    if "dest" not in args or info["blocked"]:
        return info
    dest = Path(args["dest"]).resolve()
    check(
        not dest.exists() and not dest.is_relative_to(Path(home).resolve()),
        "输出必须是安装目录之外的新目录",
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temp:
        folder = Path(temp) / "result"
        folder.mkdir()
        if direct:
            output = folder / ("Screen.cmtp" if forward else "Screen.emtp")
            info["outputSha256"] = project610.transplant(src, template, output)
            info["recordReadback"] = info["inputObjects"]
        elif forward:
            raw, index = local610.render(home, dest_size, pages)
            (folder / "Screen.cmtp").write_bytes(raw)
            save(folder / "layout-index.json", index)
            readback = load_cmt(folder / "Screen.cmtp", None)
            check(len(readback["pages"]) == len(pages), "画面回读失败")
            info.update(factorySha256=index["factorySha256"], outputSha256=index["sourceSha256"])
        else:
            export_mt(folder, codec, pages, dest_size)
        check(hashlib.sha256(src.read_bytes()).hexdigest() == digest, "源文件在处理时发生变化")
        preview(folder, dest_size, pages, forward)
        info.update(
            dest=str(dest),
            nativeReadback=True,
            files=sorted(x.name for x in folder.iterdir()) + ["report.json"],
        )
        save(folder / "report.json", info)
        folder.rename(dest)
    return info


def compare_runtime(source, runtime, index=None):
    """Compare compiled business windows only. Runtime text bounds differ by font."""
    from portable_weintek import runtime_records as rr

    path = Path(source).resolve(strict=True)
    check(path.suffix.lower() == ".cmtp", "请提供带对应索引的 CMTP")
    view = load_cmt(path, index)
    selected = {pg["id"] for pg in view["pages"]}
    b, metadata = rr.archive(runtime)
    devs, _ = rr.devices(b)
    actual = {w["id"]: w for w in rr.windows(b, devs, rr.assets(b), selected) if w["id"] in selected}
    summary = []
    differences = []
    for pg in view["pages"]:
        wid = pg["id"]
        win = actual.get(wid)
        if not win or win["status"] != "decoded" or win["canvas"] != view["canvas"]:
            differences.append(
                dict(window=wid, field="window/canvas", reason="缺少窗口、分辨率不一致或未完整解码")
            )
            continue
        old, new = pg["objects"], win["controls"]
        summary.append(
            dict(
                window=wid,
                title=pg["title"],
                sourceCount=len(old),
                compiledCount=len(new),
                bindings=sum("address" in o for o in old),
                navigation=sum("target" in o for o in old),
            )
        )
        if len(old) != len(new):
            differences.append(dict(window=wid, field="count"))
        for i, (a, c) in enumerate(zip(old, new, strict=False)):

            def compare(field, x, y, wid=wid, i=i):
                if x != y:
                    differences.append(dict(window=wid, item=i, field=field, source=x, compiled=y))

            for k in (
                "kind",
                "target",
                "device",
                "area",
                "address",
                "dataType",
                "writable",
                "decimals",
                "limits",
            ):
                if k in a:
                    compare(k, a[k], c.get(k))
            if a["kind"] != "文本":
                compare("rect", a["rect"], c.get("rect"))
            if a["kind"] in ("文本", "换页"):
                texts = c.get("textStates") or [{}]
                compare("text", a["text"], texts[0].get("text"))
            if a["kind"] in SWITCH:
                for role in ("readBinding", "writeBinding"):
                    binding = c.get(role, {})
                    for k in ("area", "address", "device"):
                        compare(role + "." + k, a[k], binding.get(k))
    return dict(
        ok=not differences,
        sourceSha256=native.digest(path.read_bytes()),
        **metadata,
        windows=summary,
        differenceCount=len(differences),
        differences=differences[:50],
        scope="仅对照索引内业务页及支持字段。不核对字体绘制边界、状态图、颜色、工程级设置及运行行为。",
        deviceActions=False,
    )
