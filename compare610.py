"""Read-only comparison of editable projects, including copies normalized by EBPro."""

from itertools import zip_longest
from pathlib import Path
import struct

from portable_weintek import alarm_native, macro_native, native, trends
import model610
import project610


def _read(path):
    file = Path(path)
    if not file.is_absolute() or file.suffix.lower() not in (".emtp", ".cmtp"):
        raise ValueError("需要可编辑工程绝对路径")
    raw = file.read_bytes()
    version = raw[8:30].decode("utf-16le")
    if version not in model610.VERSIONS:
        raise ValueError("未适配的工程版本，请先在副本上另存")
    _, body = native.decode(raw)
    is_mt = file.suffix.lower() == ".emtp"
    headers = list(project610.windows(body))
    profile, _, _ = model610.profile(body, headers, is_mt)
    return raw, body, profile, is_mt, version


def _macro_records(body):
    """Use saved records, even when the source text is not available. Never return content to the client."""
    count = model610.table_counts(body)["macros"]
    if not count:
        return []
    tag = macro_native.MACRO_TAG
    pos = body.index(tag)
    records = []
    for index in range(count):
        pos += len(tag) if index == 0 else 2
        if pos + 10 > len(body):
            raise ValueError("宏记录头不完整")
        ident = struct.unpack_from("<H", body, pos + 4)[0]
        pos += 10
        # Compare the two serialized CString fields as opaque data, not as executable text.
        start = pos
        for _ in range(2):
            pos = project610.string_end(body, pos)
        records.append((ident, body[start:pos]))
    return records


def _sections(body):
    config, tail = model610.table_regions(body)
    first = next(project610.windows(body))
    recipe = config.index(b"CEBRecipeContainerS")
    labels = config.find(b"CLabelObject", recipe)
    stop = labels if labels >= 0 else len(config)
    sections = {
        "beforeWindows": memoryview(body)[: first.start],
        "deviceSettings": config[:recipe],
        "recipeRegion": config[recipe:stop],
        "labelRegion": config[stop:],
    }
    # A tag table may have UAC address types deliberately changed by the converter.
    start = body.index(native.string("Local HMI") + b"\xff\x00") - 2 + len(config)
    sections["tags"] = body[start : len(body) - len(tail)]
    boundaries = sorted(
        (tail.index(tag) - 2, name)
        for tag, name in (
            (trends.DATA, "sampling"),
            (alarm_native.EVENT, "alarms"),
            (macro_native.MACRO_TAG, "macrosAndTail"),
        )
        if tag in tail
    )
    for i, (offset, name) in enumerate(boundaries):
        end = boundaries[i + 1][0] if i + 1 < len(boundaries) else len(tail)
        if end == len(tail) and not name.endswith("AndTail"):
            # With no later class marker we cannot attribute a changed suffix
            # to the last table. EBPro saves additional settings after it.
            name += "AndTail"
        sections[name] = tail[offset:end]
    return sections


def _window_records(body):
    """Include saved window attributes and omit unused slots after each record."""
    hs = list(project610.windows(body))
    business = {i for i, _, _ in project610.project_pages(body, hs)}
    all_pages, _ = project610.numbered_pages(body, hs)
    first = hs.index(all_pages[0][1])
    view = memoryview(body)
    result = {}
    # On the standard layout 3 through 9 are contiguous. Don't invent
    # individual numbers for older projects with holes in this range.
    early = view[hs[0].start : all_pages[0][1].start]
    if first == 7 and hs[1].title == "Common Window" and hs[6].title == "Backup":
        for index in range(first):
            w = hs[index]
            result[index + 3] = (w, None, view[w.start : hs[index + 1].start])
    end = project610.window_table_end(body, hs)
    following = 2000
    for i, w, rs in reversed(all_pages):
        stop = end - (following - i - 1) * 4
        if stop <= w.start or any(view[stop:end]):
            raise ValueError("窗口数据边界与空槽不一致")
        result[i] = (w, rs, view[w.start : stop])
        end, following = w.start, i
    return business, result, early


def _window_diffs(expected, actual):
    old, before, first = _window_records(expected)
    new, after, second = _window_records(actual)
    pages, system = [], []
    early_numbered = 3 in before and 3 in after
    if not early_numbered and first != second:
        system.append(dict(window=None, range=[3, 9], status="unresolvedLayout"))
    for number in sorted(set(before) | set(after)):
        changes = pages if number in old or number in new else system
        if number < 10 and not early_numbered:
            continue
        if number not in before or number not in after:
            changes.append(dict(window=number, status="added" if number in after else "removed"))
            continue
        w, rs, raw = before[number]
        v, ts, saved = after[number]
        if raw == saved:
            continue
        header_changed = (w.title, w.size) != (v.title, v.size)
        rows = (
            [
                [j, r[2] if r else None, t[2] if t else None]
                for j, (r, t) in enumerate(zip_longest(rs, ts))
                if r != t
            ]
            if rs is not None and ts is not None
            else None
        )
        descriptor_changed = None
        if rs is not None and ts is not None:
            old_size = len(raw) - sum(map(len, rs))
            new_size = len(saved) - sum(map(len, ts))
            descriptor_changed = raw[:old_size] != saved[:new_size]
        changes.append(
            dict(
                window=number,
                titleOrSizeChanged=header_changed,
                descriptorChanged=descriptor_changed,
                before=w.count,
                after=v.count,
                records=rows,
            )
        )
    return pages, system


def _macro_diff(expected, actual):
    try:
        orig, saved = _macro_records(expected), _macro_records(actual)
    except (ValueError, IndexError, struct.error):
        return None
    return [i + 1 for i, (a, b) in enumerate(zip_longest(orig, saved)) if a != b]


def _sampling_diff(expected, actual):
    a, b = model610.sampling_rows(expected), model610.sampling_rows(actual)
    if a is None or b is None:
        return None
    return [dict(group=i + 1, before=x, after=y) for i, (x, y) in enumerate(zip_longest(a, b)) if x != y]


def compare(source, candidate, baseline=None):
    """Compare to a fresh conversion for the actual target, or to the original for same-model saves."""
    raw, body, old, is_mt, version = _read(source)
    dest, after, new, other_mt, target_version = _read(candidate)
    if is_mt == other_mt:
        if old[0] != new[0]:
            raise ValueError("同系列另存对照必须保持原机型")
        expected = body
        mode = "sameModel"
    else:
        result, _ = model610.convert_bytes(raw, is_mt, target_model=new[0])
        expected = native.decode(result)[1]
        mode = "converted"
    a, b = _sections(expected), _sections(after)
    blocks = {key: a.get(key) == b.get(key) for key in sorted(set(a) | set(b))}
    diff, system_diff = _window_diffs(expected, after)
    macros = _macro_diff(expected, after)
    sampling = _sampling_diff(expected, after)
    report = dict(
        ok=True,
        mode=mode,
        sourceModel=old[2],
        candidateModel=new[2],
        sourceVersion=version,
        candidateVersion=target_version,
        identicalDecodedBody=expected == after,
        sourceSHA256=native.digest(raw),
        candidateSHA256=native.digest(dest),
        expectedCounts=model610.table_counts(expected),
        candidateCounts=model610.table_counts(after),
        equalSections=blocks,
        changedMacroRows=macros,
        changedSamplingSettings=sampling,
        windowDifferences=diff,
        systemWindowDifferences=system_diff,
        needsReview=version != target_version or expected != after or macros is None or sampling is None,
        note="按顺序比较记录。宏按名称及存储字段比较，取样按通道数和周期设定值比较，均从 1 开始。元件序号从 0 开始，后两列为前后类型。3 至 9 号系统窗口按整块比较，records 为 null。其他窗口的空数组表示元件记录相同。数据段可能包含相邻设置。记录一致不能证明运行行为一致。",
    )
    if baseline is not None:
        control_raw, control, model, _, v = _read(baseline)
        if old[0] != model[0] or v != target_version:
            raise ValueError("对照副本应保留源机型，并与待核对工程使用相同的保存版本")
        changed = _macro_diff(body, control)
        original, saved = _sections(body), _sections(control)
        page_changes, system_changes = _window_diffs(body, control)
        report["sameModelSave"] = dict(
            sha256=native.digest(control_raw),
            equalToSource={k: original.get(k) == saved.get(k) for k in sorted(set(original) | set(saved))},
            equalToCandidate={k: b.get(k) == saved.get(k) for k in sorted(set(b) | set(saved))},
            changedMacroRows=changed,
            macroRowsDifferentFromCandidate=_macro_diff(control, after),
            alsoChangedRows=sorted(set(changed) & set(macros))
            if changed is not None and macros is not None
            else None,
            windowDifferences=page_changes,
            systemWindowDifferences=system_changes,
            changedSamplingSettings=_sampling_diff(body, control),
            note="两次另存都出现变化只说明对应记录均被改写，不证明它们的内容或行为相同。",
        )
    return report
