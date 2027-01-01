"""Generate project-local stdio launch configurations. Never edit global settings."""

import json
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    py = root / ".venv/Scripts/python.exe"
    if not py.is_file():
        raise FileNotFoundError(py)
    conf = dict(command=str(py), args=["-I", "-X", "utf8", str(root / "server.py")], cwd=str(root))

    def dump(obj):
        return json.dumps(obj, ensure_ascii=False)

    toml = "[mcp_servers.weintek]\n" + "".join(f"{k} = {dump(v)}\n" for k, v in conf.items())
    toml += "startup_timeout_sec = 30\ntool_timeout_sec = 360\n"
    paths = {
        root / "weintek.local.json": json.dumps(
            {"mcpServers": {"weintek": conf}}, ensure_ascii=False, indent=2
        )
        + "\n",
        root / ".codex/config.toml": toml,
    }
    for path, content in paths.items():
        if path.exists() and path.read_text("utf8") != content:
            print("Existing configuration retained:", path, file=sys.stderr)
            path = path.with_suffix(path.suffix + ".new")
        path.parent.mkdir(exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
