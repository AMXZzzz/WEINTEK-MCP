"""Map the EBPro default user-account registers between cMT and MT."""

from portable_weintek import native

PAGES = ("Login & Logout", "Add account", "Delete account", "Set privilege", "Set password")
WORDS = {"8950", "8951", "8952", "8953", "8954", "8962"}
BITS = {str(895100 + i) for i in range(10)} | {str(895300 + i) for i in range(12)}
HMI = native.string("Local HMI")


def mapping(to_cmt):
    def pair(mt, cmt):
        return (mt, cmt) if to_cmt else (cmt, mt)

    def labels():
        for prefix, addrs in [("LW-", WORDS), ("LW_Bit-", BITS)]:
            for address in addrs:
                yield pair(prefix + address, "P" + prefix + address)

    return pair, dict(labels())


def plan(body, headers, to_cmt):
    """Address types, displayed addresses, UAC base word and linked tags move together."""
    pair, labels = mapping(to_cmt)

    def window_range(title):
        indexes = [i for i, w in enumerate(headers) if w.title == title]
        if len(indexes) != 1 or indexes[0] + 1 >= len(headers):
            raise ValueError(f"内置系统窗口 {title} 缺失或重名，无法核对账号地址")
        idx = indexes[0]
        return headers[idx].start, headers[idx + 1].start

    ranges = []
    for title in PAGES:
        ranges.append(window_range(title))
    # Fields encode 3 device types (read, write, control). Some controls
    # also have a separate interlock address after a Local HMI string.
    patterns = dict(
        pair(bytes.fromhex(a), bytes.fromhex(b))
        for a, b in [
            ("080000", "980000"),
            ("080800", "980800"),
            ("8f0800", "990800"),
            ("8f8f00", "999900"),
            ("088f8f", "988f99"),
            ("8f088f", "990899"),
        ]
    )
    # Five single-address status lamps use an unused write type of zero.
    if not to_cmt:
        patterns[bytes.fromhex("990000")] = bytes.fromhex("8f0000")
    else:
        patterns[bytes.fromhex("8f0000")] = bytes.fromhex("990000")
    interlock = pair(HMI + b"\x8f", HMI + b"\x99")
    edits = []
    for start, stop in ranges:
        fields = native.fields(body[start:stop])
        for k, (a, z, s) in enumerate(fields):
            a += start
            z += start
            prefix = body[a - 3 : a]
            if s in labels:
                edits.append((a, z, native.string(labels[s])))
                if body.endswith(interlock[0], 0, a):
                    edits.append((a - 1, a, interlock[1][-1:]))
                elif prefix in patterns:
                    edits.append((a - 3, a, patterns[prefix]))
                elif k == 0 or fields[k - 1][2] not in labels or fields[k - 1][1] + start != a:
                    raise ValueError(f"{s} 未知的账号元件字段")
            elif s == "895900" and body.endswith(interlock[0], 0, a):
                edits.append((a - 1, a, interlock[1][-1:]))
            elif s == "895900" and prefix == pair(bytes.fromhex("8f088f"), bytes.fromhex("990899"))[0]:
                edits.append((a - 3, a, patterns[prefix]))
    # The stock cMT screen saver uses private words, too.
    start, stop = window_range("Screen Saver")
    for a, z, s in native.fields(body[start:stop]):
        if s in ("8970", "8971", "8972"):
            a += start
            prefix = body[a - 3 : a]
            if prefix not in patterns:
                raise ValueError("屏保地址格式不匹配")
            edits.append((a - 3, a, patterns[prefix]))
    # The account base is stored separately from the system windows.
    base = pair(HMI + b"\x08", HMI + b"\x98")
    suffix = b"\x02\0" + native.string("") + native.string("8950")
    tail = headers[-1].start
    if body.count(base[0] + suffix, tail) != 1:
        raise ValueError("账号起始地址不是已验证的 8950 或存在重复，无法自动映射")
    pos = body.index(base[0] + suffix, tail) + len(HMI)
    edits.append((pos, pos + 1, base[1][-1:]))
    for addresses, types in [
        (WORDS, pair(b"\x01\x08", b"\x01\x98")),
        (BITS, pair(b"\x00\x8f", b"\x00\x99")),
    ]:
        for address in sorted(addresses):
            marker = HMI + types[0] + native.string(address)
            if body.count(marker, tail) != 1:
                raise ValueError(f"账号标签地址 {address} 未匹配")
            offset = body.index(marker, tail) + len(HMI)
            edits.append((offset, offset + 2, types[1]))
    return sorted(edits)
