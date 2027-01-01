import hashlib
import json
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

import server  # isort: skip  # sets up local vendor imports

import bridge
import local610
import model610
import project610

ROOT = server.ROOT
EXAMPLE = ROOT / "examples/mt.json"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def run(source, dest=None, direction="mt_to_cmt", **kwargs):
    if dest is not None:
        kwargs["dest"] = str(dest)
    return bridge.run(dict(source=str(source), direction=direction, **kwargs), server.HOME, server.CODEC)


class Offline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)

    def test_stdio(self):
        config = tomllib.loads((ROOT / ".codex/config.toml").read_text("utf8"))["mcp_servers"]["weintek"]
        payload = [
            dict(method="initialize", params=dict(protocolVersion="2025-06-18")),
            dict(method="tools/list"),
            dict(method="tools/call", params=dict(name="hmi_project_assembly_catalog")),
            dict(method="tools/call", params=dict(name="eb_capture_template", arguments={})),
            dict(
                method="tools/call",
                params=dict(name="wt_analyze", arguments=dict(direction="mt_to_cmt", source=str(EXAMPLE))),
            ),
            dict(method="ping"),
        ]
        lines = [json.dumps(dict(jsonrpc="2.0", id=i, **v)) for i, v in enumerate(payload)]
        lines.insert(1, json.dumps(dict(jsonrpc="2.0", method="notifications/initialized")))
        p = subprocess.run(
            [config["command"], *config["args"]],
            input="\n".join(lines) + "\n",
            encoding="utf8",
            capture_output=True,
            timeout=30,
            cwd=config["cwd"],
            check=True,
        )
        replies = [json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual([x["id"] for x in replies], list(range(len(payload))))
        res = [x["result"] for x in replies]
        self.assertEqual(res[0]["protocolVersion"], "2025-06-18")
        self.assertEqual(len(set(t["name"] for t in res[1]["tools"])), 81)
        self.assertIn("wt_mt_role_login", [t["name"] for t in res[1]["tools"]])
        self.assertEqual(len(json.loads(res[2]["content"][0]["text"])), 2)
        self.assertTrue(res[3]["isError"])
        self.assertIn("templateName required", res[3]["content"][0]["text"])
        self.assertTrue(json.loads(res[4]["content"][0]["text"])["ok"])
        self.assertEqual(res[5], {})

    def test_project_roundtrip(self):
        router = server.Router()
        src = ROOT / "examples/mt_role_login/Login.emtp"
        original = src.read_bytes()

        def invoke(source, **opts):
            return router.call("wt_convert_project", dict(source=str(source), **opts))

        target = self.path / "转换"
        preview = json.loads(invoke(src)["content"][0]["text"])
        self.assertEqual(preview["objects"], 206)
        self.assertTrue(any("LB-9061" in s for s in preview["warnings"]))
        self.assertFalse(preview["written"])
        self.assertFalse(invoke(src, dest=str(target)).get("isError"))
        self.assertTrue(invoke(src, dest=str(target)).get("isError"))
        other = self.path / "回转"
        self.assertFalse(invoke(target / "Screen.cmtp", dest=str(other)).get("isError"))
        self.assertEqual(original, (other / "Screen.emtp").read_bytes())
        self.assertEqual(original, src.read_bytes())
        wrong = self.path / "wrong.cmtp"
        wrong.write_bytes(original)
        self.assertTrue(invoke(wrong, dest=str(self.path / "bad")).get("isError"))
        self.assertFalse((self.path / "bad").exists())

    def test_project_pairs(self):
        # Exercise real 6.10 templates without copying their layout-index files.
        for code, back, canvas in [(96, 72, [800, 480]), (98, 77, [1024, 600]), (94, 71, [1024, 768])]:
            with self.subTest(canvas=canvas):
                base = self.path / str(code)
                run(EXAMPLE, base, target_canvas=canvas)
                raw = (base / "Screen.cmtp").read_bytes()
                src = self.path / f"unindexed{code}.cmtp"
                src.write_bytes(raw)
                mt = base / "MT"
                report = model610.run(src, mt)
                self.assertEqual(report["canvas"], canvas)
                self.assertEqual(report["targetModelId"], code)
                self.assertEqual(report["sourceModelId"], back)
                self.assertTrue(report["accountAddressMapping"])
                self.assertTrue(report["configurationReadback"])
                self.assertEqual(report["objects"], 13)
                self.assertEqual(load(mt / "report.json"), report)
                body, headers = project610.inspect_file(mt / "Screen.emtp")
                self.assertNotIn(model610.native.string("PLW-8952"), body)
                self.assertIn(model610.native.string("LW-8952"), body)
                self.assertTrue(any("透明度" in w for w in report["warnings"]))
                model610.run(mt / "Screen.emtp", base / "reverse")
                self.assertEqual((base / "reverse/Screen.cmtp").read_bytes(), raw)

    def test_extended_window_slots(self):
        # Exercise only the record reader. Synthetic bytes never enter the editor.
        p = project610
        body, hs = p.inspect_file(ROOT / "examples/mt_role_login/Login.emtp")
        start = hs[-1].records
        end = body.index(bytes(257 * 4) + b"\xff\xff\xff\0\xff\xfe\xff", start)
        page = body[hs[7].start : hs[8].start]
        for slot in [91, 100, 103, 1999]:
            at = end - 4 * (2000 - slot)
            extended = body[:at] + page + body[at + 4 :]
            slots = p.project_pages(extended, list(p.windows(extended)))
            self.assertEqual((slots[-1][0], len(slots[-1][2])), (slot, 42))
        with self.assertRaises(ValueError):
            p.project_pages(extended[: end + len(page) - 4], list(p.windows(extended)))

    def test_portrait_roundtrip_and_keypads(self):
        source = ROOT / "examples/mt_portrait.json"
        for w, h, mt, cmt in [(480, 800, 96, 72), (600, 1024, 98, 77), (768, 1024, 94, 71)]:
            with self.subTest(canvas=(w, h)):
                base = self.path / str(w)
                run(source, base, target_canvas=[w, h])
                original = (base / "Screen.cmtp").read_bytes()
                file = self.path / f"portrait{w}.cmtp"
                file.write_bytes(original)
                report = model610.run(file, base / "mt")
                self.assertEqual(report["windows"], [10, 11])
                self.assertEqual(report["objects"], 34)
                self.assertEqual(report["targetModelId"], mt)
                self.assertEqual(report["reviewKeypads"], [])
                result = model610.run(base / "mt/Screen.emtp", base / "cmt")
                self.assertEqual(result["targetModelId"], cmt)
                self.assertEqual((base / "cmt/Screen.cmtp").read_bytes(), original)
                for f in [file, base / "mt/Screen.emtp"]:
                    b, headers = project610.inspect_file(f)
                    pgs = project610.project_pages(b, headers)
                    self.assertEqual(headers[1].size, (w, h))
                    self.assertEqual(project610.system_anchor(headers), 82)
                    inputs = [r for i, _, rs in pgs for r in rs if r[2] == 29]
                    self.assertEqual(len(inputs), 1)
                    r = inputs[0]
                    fs = model610.native.fields(r)
                    addr = fs[6][1] + 14
                    self.assertEqual(r[addr : addr + 2], b"\x3b\0")
                    if f == file:
                        mode = fs[22][1]
                        self.assertEqual(r[mode : mode + 5], b"\x0e\x00\x02\x00\x01")
                    old = r[:addr] + b"\xc8\0" + r[addr + 2 :]
                    self.assertEqual(model610.review_keypads([(11, None, [old])], headers), [[11, 0]])
                if w == 480:
                    alt = model610.run(file, base / "emt", "eMT3070")
                    self.assertEqual(alt["targetModelId"], 52)

    def test_business_pages_between_keypads(self):
        # Use only the binary parser. Duplicate one business page in a free
        # slot just before another known system window without shifting it.
        p = project610
        b, h = p.inspect_file(ROOT / "examples/mt_role_login/Login.emtp")
        page = b[h[7].start : h[8].start]
        existing = p.project_pages(b, h)
        self.assertTrue(all(i < 50 for i, _, _ in existing))
        for slot, next_id in ((59, 60), (69, 76), (75, 76), (79, 80), (81, 82)):
            with self.subTest(slot=slot):
                following = next(w for w in h if w.title == p.SYSTEM_NAMES[next_id])
                at = following.start - 4 * (next_id - slot)
                self.assertEqual(b[at : at + 4], bytes(4))
                data = b[:at] + page + b[at + 4 :]
                pages = p.project_pages(data, list(p.windows(data)))
                self.assertEqual(len(pages), len(existing) + 1)
                self.assertEqual((pages[-1][0], len(pages[-1][2])), (slot, 42))

    def test_alternate_part_reference_and_list_tail(self):
        p = project610
        data, hs = p.inspect_file(ROOT / "examples/mt_role_login/Login.emtp")
        menu = next(r for _, _, rs in p.project_pages(data, hs) for r in rs if r[2] == 64)
        self.assertTrue(menu.endswith(bytes(5)))
        # The cMT-SVR demo defines another MFC class before CPartObject.
        ref = b"\x26\x80"
        record = ref + menu[2:]
        w = next(w for w in hs if w.title == "WINDOW_010")
        header = data[w.start : w.records]
        head = header[:-578] + b"\x02\0\0\0" + ref + header[-572:]
        body = head + record + bytes(12)
        (one,) = p.windows(body)
        self.assertEqual(one.part_ref, ref)
        following = p.Window("", (0, 0), len(body), 0, 0)
        rows, gap = p.split_page(body, one, following)
        self.assertEqual((rows, gap), ([record], 3))
        with self.assertRaises(ValueError):
            p.class_markers(body, [one, w])

    def test_sampling_tagged_multichannel(self):
        t = model610.trends
        s = model610.native.string
        config = dict(
            name="Test",
            point="A",
            device="Local HMI",
            area="LW",
            address=1,
            historyFile="log",
            periodMs=400,
        )
        row = t._group(config, 0, 0x8400)
        base = t.CONTROL_AND_CHANNEL
        # A tagged control has a variable address and channel settings array.
        ctrl = b"\x01" + base[1:13] + b"\x05\0LW-80\x02\x03\0tag" + base[19:25]
        ctrl += b"\x02\0\0\0" + base[29:] * 2
        data = b"\x01\0" + row.replace(base + b"\x01\0", ctrl + b"\x02\0")
        data += b"\x02\x84\x02" + s("B") + b"\x02\x01\0\x01\0" + model610.alarm_native.EVENT
        self.assertEqual(model610.sampling_rows(data), [dict(group=1, channels=2, periodMs=400)])
        self.assertIsNone(model610.sampling_rows(data.replace(ctrl + b"\x02\0", ctrl + b"\x01\0")))

    def test_nonempty_tables(self):
        root = self.path / "test"
        run(EXAMPLE, root, target_canvas=[1024, 600])
        n = model610.native
        header, body = n.decode((root / "Screen.cmtp").read_bytes())
        pos = body.index(b"CEBRecipeContainerS") + len(b"CEBRecipeContainerS") + 2
        self.assertEqual(body[pos : pos + 4], bytes(4))
        blob = n.recipes([("Batch", ["Speed", "Time"], [dict(Speed=25, Time=10), dict(Speed=90, Time=40)])])
        modified = n.splice(body, [(pos, pos + 4, b"\1\0\0\0" + blob)])
        src = root / "table.cmtp"
        src.write_bytes(n.encode(header, modified))
        result = model610.run(src, root / "mt")
        self.assertEqual((result["recipes"], result["alarms"]), (1, 1))
        after, _ = project610.inspect_file(root / "mt/Screen.emtp")
        self.assertEqual(model610.table_regions(modified), model610.table_regions(after))
        self.assertEqual(after.count(blob), 1)
        self.assertNotIn("Batch", (root / "mt/CHECK.md").read_text("utf8"))

    def test_sampling_diff_and_limits(self):
        # Exercise the parser with artificial records only. No editor is involved.
        from compare610 import compare

        t, n = model610.trends, model610.native
        root = self.path / "panel"
        run(EXAMPLE, root, target_canvas=[800, 480])
        model610.run(root / "Screen.cmtp", root / "mt", "MT8070iE")
        header, body = n.decode((root / "mt/Screen.emtp").read_bytes())
        start = body.index(model610.alarm_native.EVENT) - 4
        self.assertEqual(body[start : start + 2], bytes(2))
        groups = t.plan(
            [{"名称": f"Test{i}", "点位": "HiddenSampleName", "周期秒": i, "保存天数": 0} for i in (1, 2)],
            {"HiddenSampleName": dict(dataType="UINT16", device="Local HMI", area="LW", address=100)},
        )
        payload = b"".join(t._group(c, i, 0x8400) for i, c in enumerate(groups))
        added = n.splice(body, [(start, start + 2, b"\2\0" + payload)])
        src = root / "sampling.emtp"
        src.write_bytes(n.encode(header, added))
        result = model610.run(src, root / "converted")
        self.assertEqual(result["sourceModelId"], 90)
        self.assertEqual(
            result["samplingRows"], [dict(group=i, channels=1, periodMs=i * 1000) for i in (1, 2)]
        )
        self.assertNotIn("HiddenSampleName", (root / "converted/CHECK.md").read_text("utf8"))
        converted = root / "converted/Screen.cmtp"
        self.assertEqual(compare(src, converted)["changedSamplingSettings"], [])
        hh, cmt = n.decode(converted.read_bytes())
        changed = dict(groups[1], periodMs=3000)
        alt = root / "alternate.cmtp"
        alt.write_bytes(
            n.encode(hh, cmt.replace(t._group(groups[1], 1, 0x8400), t._group(changed, 1, 0x8400)))
        )
        diff = compare(src, alt)
        self.assertEqual(diff["changedSamplingSettings"][0]["after"]["periodMs"], 3000)
        self.assertFalse(diff["equalSections"]["sampling"])
        self.assertTrue(diff["needsReview"])
        self.assertIsNone(model610.sampling_rows(added[: added.index(t.FORMAT) + 1]))
        too_many = root / "large.emtp"
        too_many.write_bytes(n.encode(header, n.splice(added, [(start, start + 2, b"\x29\0")])))
        self.assertFalse(model610.run(too_many)["ok"])
        with self.assertRaisesRegex(model610.UnsupportedLayout, "上限 40"):
            model610.run(too_many, root / "not-written")
        self.assertFalse((root / "not-written").exists())

    def test_drop_repeated(self):
        from convert_project import convert_one

        src = self.path / "角色 登录.emtp"
        src.write_bytes((ROOT / "examples/mt_role_login/Login.emtp").read_bytes())
        first, _ = convert_one(src)
        original = (first / "Screen.cmtp").read_bytes()
        other, _ = convert_one(src)
        self.assertNotEqual(first, other)
        self.assertEqual((other / "Screen.cmtp").read_bytes(), original)
        self.assertTrue((other / "CHECK.md").is_file())

    def test_unsupported_layout_does_not_publish(self):
        # Exercise the gate separately from the compiler. A successful inventory
        # alone does not make a custom system layout safe to publish.
        from unittest.mock import patch

        source = ROOT / "examples/mt_role_login/Login.emtp"
        data, hs = project610.inspect_file(source)
        pages = project610.project_pages(data, hs)
        target = self.path / "blocked"
        with (
            patch.object(project610, "windows", return_value=hs[:-1]),
            patch.object(project610, "custom_pages", return_value=pages),
        ):
            report = model610.run(source)
            self.assertFalse(report["ok"])
            self.assertEqual(report["objects"], 206)
            self.assertTrue(report["issues"])
            with self.assertRaises(model610.UnsupportedLayout):
                model610.run(source, target)
            self.assertFalse(target.exists())

    def test_all_incompatible_controls_on_preview_and_export(self):
        # Change two independent attributes of a valid project in memory.
        # This is a parser fixture and is never sent to the editor.
        src = ROOT / "examples/mt_role_login/Login.emtp"
        raw, _ = model610.convert_bytes(src.read_bytes(), True)
        n = model610.native
        head, body = n.decode(raw)
        pages = project610.project_pages(body, list(project610.windows(body)))
        edits = []
        expected = []
        for i, w, records in pages:
            for j, r in enumerate(records):
                if (i, r[2]) not in ((10, 33), (16, 64)) or r[:2] != w.part_ref:
                    continue
                fields = n.fields(r)
                if r[2] == 33:
                    pos = fields[11][1]
                    if r[pos] != 2:
                        continue
                    pos += 8
                else:
                    pos = fields[16][1]
                index = body.index(r, w.records - 194) + pos
                edits.append((index, index + 1, bytes([body[index] ^ 1])))
                expected.append((i, j, r[2]))
        self.assertEqual(len(expected), 2)
        sample = self.path / "custom.cmtp"
        changed = n.encode(head, n.splice(body, edits))
        sample.write_bytes(changed)
        inventory = model610.run(sample)
        self.assertFalse(inventory["ok"])
        self.assertEqual(
            [(v["window"], v["object"], v["type"]) for v in inventory["incompatibleControls"]],
            expected,
        )
        dest = self.path / "未生成"
        response = server.Router().call("wt_convert_project", dict(source=str(sample), dest=str(dest)))
        self.assertTrue(response["isError"])
        self.assertEqual(json.loads(response["content"][0]["text"]), inventory)
        self.assertFalse(dest.exists())
        self.assertEqual(sample.read_bytes(), changed)

    def test_control_review_skips_drawings_and_keeps_positions(self):
        w = project610.Window("Fast Selection", (800, 480), 0, 0, 3)
        rows = [b"\x01\x80\x2e", b"\x13\x80\x04", b"\x01\x80\x2e", b"\x01\x80\x29", b"\x01\x80\x32"]
        controls, notes = model610.control_review([(70, w, rows)], [w], True)
        self.assertEqual({r["type"]: r["objects"] for r in controls}, {46: [0, 2], 41: [3], 50: [4]})
        self.assertTrue(any("快速选择" in msg for msg in notes))
        self.assertTrue(any("事件显示" in msg for msg in notes))
        self.assertTrue(all(r["window"] == 70 for r in controls))

    def test_read_unpaired_resolution(self):
        base = self.path / "hdmi"
        run(EXAMPLE, base, target_canvas=[1920, 1080])
        src = self.path / "only.cmtp"
        src.write_bytes((base / "Screen.cmtp").read_bytes())
        r = model610.run(src)
        self.assertFalse(r["ok"] or r["written"] or r["roundTripVerified"])
        self.assertEqual(r["windows"], [10, 11])
        self.assertEqual([x["objects"] for x in r["windowChecks"]], [8, 5])
        self.assertEqual(r["sourceModelId"], 76)
        self.assertIsNone(r["targetModel"])
        with self.assertRaises(model610.UnsupportedLayout):
            model610.run(src, self.path / "bad")
        self.assertFalse((self.path / "bad").exists())

    def test_compare_project(self):
        from compare610 import compare

        src = ROOT / "examples/mt_role_login/Login.emtp"
        output = self.path / "out"
        model610.run(src, output)
        candidate = output / "Screen.cmtp"
        via_mcp = server.Router().call(
            "wt_compare_project", dict(source=str(src), candidate=str(candidate))
        )
        actual = json.loads(via_mcp["content"][0]["text"])
        self.assertTrue(actual["identicalDecodedBody"])
        self.assertFalse(actual["needsReview"])
        self.assertEqual(actual["changedMacroRows"], [])
        self.assertFalse(actual["windowDifferences"])
        self.assertFalse(actual["systemWindowDifferences"])
        self.assertTrue(actual["equalSections"]["beforeWindows"])
        self.assertTrue(all(actual["equalSections"].values()))
        self.assertNotIn("macro_command", json.dumps(actual))
        # Compare a same-model save with a known, local-only comment change.
        raw = src.read_bytes()
        n = model610.native
        head, body = n.decode(raw)
        marker = "输送线角色管理".encode("utf-16le")
        self.assertEqual(body.count(marker), 1)
        modified = body.replace(marker, "测试线角色管理".encode("utf-16le"))
        after = self.path / "changed.emtp"
        after.write_bytes(n.encode(head, modified))
        diff = compare(src, after, baseline=after)
        self.assertTrue(diff["needsReview"])
        self.assertEqual(diff["changedMacroRows"], [1])
        self.assertEqual(diff["sameModelSave"]["alsoChangedRows"], [1])
        self.assertEqual(diff["sameModelSave"]["macroRowsDifferentFromCandidate"], [])
        self.assertFalse(diff["equalSections"]["macrosAndTail"])
        self.assertNotIn("测试线", json.dumps(diff, ensure_ascii=False))
        with self.assertRaises(ValueError):
            compare(src, after, baseline=candidate)

    def test_system_window_and_descriptor_comparison(self):
        from compare610 import compare

        src = ROOT / "examples/mt_role_login/Login.emtp"
        n = model610.native
        head, body = n.decode(src.read_bytes())
        hs = list(project610.windows(body))
        changed = bytearray(body)
        # A common screen and a business window both receive a header-only edit.
        # A stock keyboard receives a record edit. No editor sees this fixture.
        changed[hs[1].records - 495] ^= 1
        changed[hs[7].records - 495] ^= 1
        pages = project610.numbered_pages(body, hs)[0]
        w, r = next((w, rs[0]) for i, w, rs in pages if i == 50)
        changed[body.index(r, w.records - 194) + 100] ^= 1
        sample = self.path / "headers.emtp"
        sample.write_bytes(n.encode(head, bytes(changed)))
        report = compare(src, sample, baseline=src)
        self.assertTrue(report["needsReview"])
        self.assertEqual(report["sameModelSave"]["systemWindowDifferences"], [])
        self.assertTrue(report["equalSections"]["beforeWindows"])
        (main,) = report["windowDifferences"]
        self.assertEqual((main["window"], main["records"]), (10, []))
        self.assertTrue(main["descriptorChanged"])
        common, keyboard = report["systemWindowDifferences"]
        self.assertEqual(common["window"], 4)
        self.assertIsNone(common["records"])
        self.assertEqual(keyboard["window"], 50)
        self.assertEqual(keyboard["records"], [[0, r[2], r[2]]])
        self.assertFalse(keyboard["descriptorChanged"])

    def test_choose_model(self):
        root = self.path / "test"
        run(EXAMPLE, root, target_canvas=[1024, 600])
        src = root / "Screen.cmtp"
        a = model610.run(src, root / "mt", "MT8102iP")
        self.assertEqual(a["targetModelId"], 44)
        b = model610.run(root / "mt/Screen.emtp", root / "cmt", "cMT3072")
        self.assertEqual(a["sourceSHA256"], b["outputSHA256"])
        for bad in ("cMT2105X", "MT8071iE", "MT9999"):
            with self.assertRaises(ValueError):
                model610.run(src, root / "bad", bad)
            self.assertFalse((root / "bad").exists())

    def test_role_login(self):
        router = server.Router()
        target = self.path / "角色模板"
        args = {"dest": str(target)}
        result = router.call("wt_mt_role_login", args)
        self.assertTrue(json.loads(result["content"][0]["text"])["ok"])
        for name in ("Login.emtp", "README.md", "Session.txt", "manifest.json"):
            self.assertEqual(
                (target / name).read_bytes(), (ROOT / "examples/mt_role_login" / name).read_bytes()
            )
        self.assertEqual(load(target / "manifest.json")["version"], "1.0.1")
        code = (target / "Session.txt").read_text("utf8")
        pulse = [line.strip() for line in code.splitlines() if ",LB,9061," in line]
        self.assertEqual(
            pulse, [f'SetData({value},"Local HMI",LB,9061,1)' for value in ("off", "on", "off")]
        )
        raw = (target / "Login.emtp").read_bytes()
        cmt = model610.convert_bytes(raw, True)[0]
        for project in (raw, cmt, model610.convert_bytes(cmt, False)[0]):
            self.assertEqual(model610.native.decode(project)[1].count(model610.native.string(code)), 1)
        (target / "Session.txt").write_bytes(b"edited")
        self.assertTrue(router.call("wt_mt_role_login", args)["isError"])
        self.assertEqual((target / "Session.txt").read_bytes(), b"edited")
        self.assertTrue(router.call("wt_mt_role_login", {"dest": "relative"})["isError"])

    def test_roundtrip(self):
        a, b = self.path / "cmt", self.path / "mt"
        r = run(EXAMPLE, a)
        self.assertEqual({10: 10, 20: 11}, r["windowMap"])
        self.assertEqual(13, run(a / "Screen.cmtp", b, "cmt_to_mt")["mappedObjects"])
        pages = load(b / "mt.json")["pages"]
        self.assertEqual([p["objects"][-1]["targetWindow"] for p in pages], [11, 10])
        self.assertEqual("momentary", pages[1]["objects"][-2]["switchMode"])
        self.assertTrue(pages[0]["objects"][4]["readOnly"])
        self.assertEqual(pages[1]["objects"][2]["devMax"], 250)
        self.assertEqual("301", pages[1]["objects"][2]["address"])
        self.assertEqual(1, pages[0]["objects"][4]["decimals"])
        with self.assertRaises(ValueError):
            run(EXAMPLE, a)
        bad = load(a / "layout-index.json")
        bad["sourceSha256"] = "0" * 64
        bridge.save(a / "wrong.json", bad)
        with self.assertRaises(ValueError):
            run(a / "Screen.cmtp", self.path / "invalid", "cmt_to_mt", index=str(a / "wrong.json"))
        self.assertFalse((self.path / "invalid").exists())

    def test_unindexed_native(self):
        source = self.path / "source"
        run(EXAMPLE, source)
        original = source / "Screen.cmtp"
        loose = self.path / "unindexed.cmtp"
        loose.write_bytes(original.read_bytes())
        indexed = bridge.load_cmt(original, None)
        plain = bridge.load_cmt(loose, None, server.CODEC)
        self.assertEqual(indexed["pages"], plain["pages"])
        self.assertEqual(indexed["canvas"], plain["canvas"])

    def test_native_role_audit(self):
        src = ROOT / "examples/mt_role_login/Login.emtp"
        out = self.path / "blocked"
        info = run(src, out, native_project=True)
        self.assertEqual([p["id"] for p in info["nativeWindows"]], [10, 11, 12, 13, 16, 17])
        self.assertEqual(info["inputObjects"], 206)
        self.assertIn("macros", [x.get("section") for x in info["issues"]])
        self.assertFalse(out.exists())

    def test_native_project_roundtrip(self):
        if not (ROOT / "work/native610/BlankMT.emtp").exists():
            self.skipTest("需要已升级的 MT 模板")
        src = self.path / "original"
        run(EXAMPLE, src)
        mt, cmt = self.path / "mt", self.path / "cmt"
        a = run(src / "Screen.cmtp", mt, "cmt_to_mt", native_project=True)
        self.assertTrue(a["ok"], a["issues"])
        b = run(mt / "Screen.emtp", cmt, native_project=True)
        self.assertTrue(b["ok"], b["issues"])
        self.assertEqual(a["recordReadback"], b["recordReadback"])
        self.assertEqual(
            bridge.load_cmt(src / "Screen.cmtp", None)["pages"],
            bridge.load_cmt(cmt / "Screen.cmtp", None, server.CODEC)["pages"],
        )

    def test_template_matrix(self):
        for key in local610.PROFILES:
            with self.subTest(canvas=key):
                size = list(map(int, key.split("x")))
                result = run(EXAMPLE, self.path / key, target_canvas=size)
                self.assertTrue(result["nativeReadback"])
                view = bridge.load_cmt(self.path / key / "Screen.cmtp", None)
                self.assertEqual(size, view["canvas"])
                self.assertEqual(2, len(view["pages"]))

    def test_fail_closed(self):
        for changes in [
            dict(enableAddress="0"),
            dict(securityClass="A"),
            dict(holdTimeSec=2),
            dict(device="PLC"),
            dict(device="Modbus"),
            dict(dynamicLimit=True),
            dict(address="9018"),
            dict(type="toggle_switch"),
            dict(acl="admin"),
            dict(x=-1),
            dict(writeAddress="99"),
            dict(switchMode="unknown"),
        ]:
            with self.subTest(change=changes):
                data = load(EXAMPLE)
                data["pages"][1]["objects"][-2].update(changes)
                path = self.path / "bad.json"
                bridge.save(path, data)
                out = self.path / "bad"
                self.assertFalse(run(path, out)["ok"])
                self.assertFalse(out.exists())
        data = load(EXAMPLE)
        data["pages"].pop()
        bridge.save(path, data)
        self.assertFalse(run(path, out)["ok"])

    def test_bit_modes_and_binary(self):
        data = load(EXAMPLE)
        pg = data["pages"][1]
        pg["objects"] = [
            dict(pg["objects"][-2], switchMode=k, y=30 + i * 90) for i, k in enumerate(bridge.BIT)
        ]
        data["pages"] = [pg]
        bridge.save(self.path / "actions.json", data)
        run(self.path / "actions.json", self.path / "a")
        run(self.path / "a/Screen.cmtp", self.path / "b", "cmt_to_mt")
        r = run(self.path / "b/window-10.bin", self.path / "c", source_canvas=[1024, 600])
        self.assertTrue(r["ok"], r)
        result = bridge.load_cmt(self.path / "c/Screen.cmtp", None)
        self.assertEqual([o["kind"] for o in result["pages"][0]["objects"]], list(bridge.BIT.values()))

    def test_cmt_request(self):
        r = run(ROOT / "vendor/cmt/examples/starter/request.json", self.path / "mt", "cmt_to_mt")
        self.assertEqual(8, r["mappedObjects"])
        self.assertTrue((self.path / "mt/window-10.bin").is_file())

    @unittest.skipUnless((ROOT / "work/upstream/heating/Demo.cmtp").is_file(), "optional upstream release")
    def test_four_pages(self):
        raw = ROOT / "work/upstream/heating/Demo.cmtp"
        for row in (raw.parent / "SHA256SUMS.txt").read_text("utf8").splitlines():
            sha, name = row.split("  ")
            self.assertEqual(sha, hashlib.sha256((raw.parent / name).read_bytes()).hexdigest())
        a, b = self.path / "mt", self.path / "back"
        result = run(raw, a, "cmt_to_mt")
        self.assertEqual((397, 385), (result["inputObjects"], result["mappedObjects"]))
        self.assertEqual(385, run(a / "mt.json", b)["mappedObjects"])
        before = bridge.load_cmt(raw, None)
        after = bridge.load_cmt(b / "Screen.cmtp", None)
        for p, q in zip(before["pages"], after["pages"], strict=True):
            for x, y in zip([o for o in p["objects"] if o["kind"] != "直线"], q["objects"], strict=True):
                for k in [
                    "kind",
                    "device",
                    "area",
                    "address",
                    "writable",
                    "dataType",
                    "decimals",
                    "limits",
                    "target",
                    "text",
                    "text1",
                    "rect",
                ]:
                    self.assertEqual(x.get(k), y.get(k), k)

    @unittest.skipUnless(
        (ROOT / "work/heating_return/Screen.cxob").is_file(), "requires an existing EBPro build"
    )
    def test_official_runtime(self):
        path = ROOT / "work/heating_return/Screen.cmtp"
        result = bridge.compare_runtime(path, path.with_suffix(".cxob"))
        self.assertTrue(result["ok"], result)
        self.assertEqual(385, sum(w["compiledCount"] for w in result["windows"]))
        self.assertEqual(64, sum(w["bindings"] for w in result["windows"]))
        self.assertEqual(12, sum(w["navigation"] for w in result["windows"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
