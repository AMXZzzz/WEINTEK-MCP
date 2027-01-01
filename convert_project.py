"""Drag-and-drop entry point. The MCP and command line use the same converter."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402 — loads the local vendor packages


def convert_one(source):
    path = Path(source).resolve(strict=True)
    if path.suffix.lower() not in (".emtp", ".cmtp"):
        raise ValueError("仅支持可编辑的 .emtp 或 .cmtp 工程")
    target = "cMT" if path.suffix.lower() == ".emtp" else "MT"
    folder = path.with_name(f"{path.stem}_to_{target}")
    candidate = folder
    i = 2
    while candidate.exists():
        candidate = folder.with_name(f"{folder.name}_{i}")
        i += 1
    report = server.model610.run(path, candidate)
    return candidate, report


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1]:
        print("请将一个 .emtp 或 .cmtp 文件拖到 Convert-Project.cmd。")
        sys.exit(2)
    try:
        folder, report = convert_one(sys.argv[1])
    except server.model610.UnsupportedLayout as exc:
        report = exc.inventory
        print(f"未生成工程。已清点 {len(report['windows'])} 个窗口、{report['objects']} 个元件。")
        for item in report["issues"] + report["warnings"]:
            print("-", item)
        sys.exit(1)
    except Exception as exc:
        print("转换失败，请检查工程或选择其他机型。", exc)
        sys.exit(1)
    print(f"{report['sourceModel']} → {report['targetModel']}，已通过双向文件回读。")
    print(f"可编辑工程  {folder / report['file']}")
    print(f"核对清单    {folder / 'CHECK.md'}")
    print("请在 EasyBuilder Pro 中打开副本编译并检查以下提示。")
    for item in report["warnings"]:
        print("-", item)
