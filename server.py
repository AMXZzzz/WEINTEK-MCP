"""WEINTEK-MCP: one local stdio endpoint, two upstream implementations."""

import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
MT = ROOT / "build/mt/WeintekMcp.exe"
CODEC = MT.with_name("MtCodec.exe")
sys.path.insert(0, str(ROOT / "vendor/cmt"))
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("WEINTEK_NATIVE_ASSET_DIR", str(ROOT / "work/controls"))
from portable_weintek import engine, vendor  # noqa: E402
from portable_weintek import server as cmt  # noqa: E402

import bridge  # noqa: E402
import local610  # noqa: E402
import model610  # noqa: E402


def configure_home():
    try:
        home = vendor.discover(
            "EasyBuilder Pro.exe",
            (Path(os.environ["EBPRO_DIR"]) / "EasyBuilder Pro.exe" if os.getenv("EBPRO_DIR") else None),
        ).parent
    except FileNotFoundError:
        home = Path(os.environ.get("EBPRO_HOME", r"D:\EBpro"))
    os.environ["EBPRO_HOME"] = os.environ["EBPRO_DIR"] = str(home)
    return home


HOME = configure_home()


def call_mt(method, params):
    # Each request is self-contained. No second long-lived server or open port.
    lines = [
        dict(
            jsonrpc="2.0",
            id=1,
            method="initialize",
            params=dict(
                protocolVersion="2024-11-05",
                capabilities={},
                clientInfo=dict(name="WEINTEK-MCP", version="0.1"),
            ),
        ),
        dict(jsonrpc="2.0", method="notifications/initialized"),
        dict(jsonrpc="2.0", id=2, method=method, params=params),
    ]
    p = subprocess.run(
        [str(MT)],
        input="".join(dump(x) + "\n" for x in lines),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=150,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    answers = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    if p.returncode or not answers or answers[-1].get("id") != 2:
        raise RuntimeError(p.stderr[:1000] or "MT 服务未返回有效响应")
    if "error" in answers[-1]:
        raise ValueError(answers[-1]["error"]["message"])
    result = answers[-1]["result"]
    if method == "tools/call" and result.get("content"):
        try:
            reply = json.loads(result["content"][0]["text"])
            if isinstance(reply, dict) and (reply.get("success") is False or reply.get("passed") is False):
                result["isError"] = True
        except (ValueError, KeyError):
            pass
    return result


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def spec(name, description, fields, required=()):
    return dict(
        name=name,
        description=description,
        inputSchema=dict(
            type="object", properties=fields, additionalProperties=False, required=list(required)
        ),
    )


CANVAS = dict(type="array", minItems=2, maxItems=2, items=dict(type="integer", minimum=1, maximum=8192))
FIELDS = dict(
    direction=dict(type="string", enum=["mt_to_cmt", "cmt_to_mt"]),
    source=dict(
        type="string",
        description="MT 画面 JSON / .bin / .emtp，或 cMT 需求 JSON / .cmtp。支持部分无索引 6.10 工程。",
    ),
    native_project=dict(
        type="boolean", description="直接移植同分辨率工程业务窗口。只迁移画面，不覆盖目标系统配置。"
    ),
    source_canvas={**CANVAS, "description": "输入没有画布信息时必填，如 [1024,600]"},
    target_canvas={**CANVAS, "description": "默认沿用源画布。尺寸变化时按宽高分开缩放"},
    index=dict(type="string", description="可选，源 CMTP 对应的 layout-index.json"),
)
LOCAL = [
    spec(
        "wt_compare_project",
        "只读核对原工程和转换后或另存的工程。可用同机型另存副本区分编辑器改写。不会返回宏正文或账号明细。",
        {
            "source": {"type": "string"},
            "candidate": {"type": "string"},
            "baseline": {
                "type": "string",
                "description": "与原工程相同机型、与候选工程相同保存版本的另存对照副本",
            },
        },
        ["source", "candidate"],
    ),
    spec(
        "wt_convert_project",
        "离线整工程换型，EBPro 6.10.02.421/392、6.10.01.465 同分辨率 MT 和 cMT 原生双向转换（800×480、1024×600、1024×768 及对应竖屏）。机型组合见 wt_status 的 projectPairs。省略 dest 只预检。",
        {
            "source": {"type": "string"},
            "dest": {"type": "string", "description": "不存在的新目录绝对路径"},
            "target_model": {"type": "string", "enum": sorted(model610.NAMES)},
        },
        ["source"],
    ),
    spec(
        "wt_mt_role_login",
        "导出 MT 1024×600 三角色登录模板、新工程、中文注释宏及接入说明。仅新建目录，不合并已有工程。",
        {"dest": {"type": "string", "minLength": 1, "description": "尚不存在的目标目录绝对路径"}},
        ["dest"],
    ),
    spec("wt_status", "检查两个后端、安装路径、模板指纹和桥接能力，不接触编辑器。", {}),
    spec(
        "wt_analyze",
        "只读检查画面迁移，返回工程窗口、阻断项和显示差异。",
        FIELDS,
        ["direction", "source"],
    ),
    spec(
        "wt_convert",
        "离线迁移画面到新目录。native_project=true 从原生工程直接生成同尺寸 EMTP 或 CMTP，系统配置使用目标模板。默认反向输出 MT JSON 与剪贴板文件。",
        {**FIELDS, "dest": {"type": "string", "description": "不存在的新目录"}},
        ["direction", "source", "dest"],
    ),
    spec(
        "wt_compare_runtime",
        "核对带索引的源 CMTP 和编译后 CXOB 中的画面元件、地址、限值及跳页。仅比较已登记业务窗口。",
        dict(source={"type": "string"}, runtime={"type": "string"}, index={"type": "string"}),
        ["source", "runtime"],
    ),
]


def export_role_login(dest):
    if not isinstance(dest, str) or not Path(dest).is_absolute():
        raise ValueError("请提供新目录的绝对路径")
    source = ROOT / "examples/mt_role_login"
    target = Path(dest)
    files = ("Login.emtp", "Session.txt", "README.md", "manifest.json")
    if not all((source / name).is_file() for name in files):
        raise FileNotFoundError("请安装完整的 examples/mt_role_login 模板目录")
    target.mkdir(parents=True, exist_ok=False)
    for name in files:
        shutil.copyfile(source / name, target / name)
    return dict(
        ok=True,
        project=str(target / "Login.emtp"),
        guide=str(target / "README.md"),
        template=json.loads((source / "manifest.json").read_text("utf-8-sig")),
    )


class Router:
    def __init__(self):
        self.tools = {}
        self.backends = {}
        self.mt_error = None
        try:
            mts = call_mt("tools/list", {})["tools"]
        except Exception as e:
            self.mt_error = str(e)
            mts = []
        for kind, group in (
            ("bridge", LOCAL),
            ("mt", mts),
            ("cmt", cmt.message(dict(id=1, method="tools/list"))["result"]["tools"]),
        ):
            for tool in group:
                name = tool["name"]
                if name in self.tools:
                    raise ValueError("重名工具 " + name)
                self.tools[name] = tool
                self.backends[name] = kind

    def status(self):
        from collections import Counter

        def match(name, expected):
            filename = HOME / "project" / name
            return filename.is_file() and local610.n.digest(filename.read_bytes()) == expected

        return dict(
            server="WEINTEK-MCP",
            tools=len(self.tools),
            groups=dict(Counter(self.backends.values())),
            mt="1.9.1",
            mtError=self.mt_error,
            codec=CODEC.is_file(),
            cmt="1.12.2",
            ebpro=str(HOME),
            editorInstalled=(HOME / "EasyBuilder Pro.exe").is_file(),
            upstream609={p["id"]: match(p["baseFile"], p["sha256"]) for p in engine.profiles().values()},
            bridge610={
                key: match("template_" + key + ".cmtp", v[0]) for key, v in local610.PROFILES.items()
            },
            projectModels=sorted(model610.NAMES),
            projectPairs=[
                dict(canvas=list(canvas), mt=[row[2] for row in mt], cmt=[row[2] for row in cmt])
                for canvas, (mt, cmt) in model610.PAIRS.items()
            ],
            projectVersions=list(model610.VERSIONS),
            scope="支持无索引原生画面读取和已适配机型的整工程双向换型。不会下载至设备。",
        )

    def call(self, name, args):
        try:
            kind = self.backends.get(name)
            if not kind:
                raise ValueError("未知工具 " + str(name))
            if not isinstance(args, dict):
                raise ValueError("arguments 必须为对象")
            params = dict(name=name, arguments=args)
            if kind == "mt":
                return call_mt("tools/call", params)
            if kind == "cmt":
                return cmt.message(dict(id=1, method="tools/call", params=params))["result"]
            schema = self.tools[name]["inputSchema"]
            if set(args) - set(schema["properties"]) or not set(schema["required"]) <= args.keys():
                raise ValueError("参数不符合 " + name + " 的输入定义")
            if name == "wt_status":
                data = self.status()
            elif name == "wt_compare_project":
                import compare610

                data = compare610.compare(**args)
            elif name == "wt_convert_project":
                try:
                    data = model610.run(**args)
                except model610.UnsupportedLayout as error:
                    data = error.inventory
            elif name == "wt_mt_role_login":
                data = export_role_login(**args)
            elif name == "wt_compare_runtime":
                data = bridge.compare_runtime(**args)
            else:
                data = bridge.run(args, HOME, CODEC)
            result = dict(content=[dict(type="text", text=dump(data))])
            if name in ("wt_convert", "wt_convert_project", "wt_compare_runtime") and not data.get("ok"):
                result["isError"] = True
            return result
        except Exception as e:
            return dict(isError=True, content=[dict(type="text", text=f"{type(e).__name__}: {e}")])

    def rpc(self, req):
        if (
            not isinstance(req, dict)
            or req.get("jsonrpc") != "2.0"
            or not isinstance(req.get("method"), str)
        ):
            return failure(None, -32600, "Invalid request")
        if "id" not in req:
            return None
        method, params = req["method"], req.get("params", {})
        if not isinstance(params, dict):
            return failure(req["id"], -32602, "Invalid params")
        if method == "initialize":
            version = params.get("protocolVersion")
            supported = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
            result = dict(
                protocolVersion=version if version in supported else supported[0],
                serverInfo=dict(name="WEINTEK-MCP", version="0.1.0"),
                capabilities=dict(tools={"listChanged": False}),
                instructions="eb_ 操作当前 MT 编辑器，hmi_ 调用 cMT 上游，wt_ 做离线画面迁移。先 wt_status 和 wt_analyze。只对副本做写入与编译。",
            )
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": list(self.tools.values())}
        elif method == "tools/call":
            if not isinstance(params.get("name"), str):
                return failure(req["id"], -32602, "Missing tool name")
            result = self.call(params["name"], params.get("arguments", {}))
        else:
            return failure(req["id"], -32601, "Method not found")
        return dict(jsonrpc="2.0", id=req["id"], result=result)


def failure(ident, code, message):
    return dict(jsonrpc="2.0", id=ident, error=dict(code=code, message=message))


def main():
    for s in (sys.stdin, sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument(
        "mode",
        choices=("stdio", "tools", "status", "call", "analyze", "convert", "project", "compare-project"),
        default="stdio",
        nargs="?",
    )
    p.add_argument("name", nargs="?")
    p.add_argument("--args", type=Path)
    p.add_argument("--source")
    p.add_argument("--dest")
    p.add_argument("--index")
    p.add_argument("--target-model")
    p.add_argument("--candidate")
    p.add_argument("--baseline")
    p.add_argument("--native-project", action="store_true", default=None)
    for flag in ("source", "target"):
        p.add_argument("--" + flag + "-canvas", type=int, nargs=2)
    args = p.parse_args()
    r = Router()
    if args.mode == "stdio":
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
                with contextlib.redirect_stdout(sys.stderr):
                    res = r.rpc(obj)
                if res is not None:
                    print(dump(res), flush=True)
            except json.JSONDecodeError:
                print(dump(failure(None, -32700, "Parse error")), flush=True)
            except Exception as e:
                print(dump(failure(None, -32603, str(e))), flush=True)
        return 0
    if args.mode == "tools":
        print(dump(list(r.tools.values())))
        return 0
    if args.mode == "compare-project":
        name = "wt_compare_project"
        options = dict(source=args.source, candidate=args.candidate, baseline=args.baseline)
    elif args.mode == "project":
        name = "wt_convert_project"
        options = dict(source=args.source, dest=args.dest, target_model=args.target_model)
    elif args.mode in ("analyze", "convert"):
        name = "wt_" + args.mode
        options = {
            k: v for k, v in vars(args).items() if k not in ("args", "mode", "name") and v is not None
        }
        options["direction"] = args.name
    else:
        name = "wt_status" if args.mode == "status" else args.name
        options = json.loads(args.args.read_text("utf-8-sig")) if args.args else {}
    result = r.call(name, options)
    print(result["content"][0]["text"])
    return int(bool(result.get("isError")))


if __name__ == "__main__":
    sys.exit(main())
