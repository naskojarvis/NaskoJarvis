"""Runs one of Nasko's self-made tools in its own process: python -I forge_run.py FILE FUNCTION, arguments as JSON on stdin."""
import importlib.util
import json
import sys

if __name__ == "__main__":
    path, name = sys.argv[1:3]
    args = json.loads(sys.stdin.read() or "{}")
    spec = importlib.util.spec_from_file_location("my_tool", path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        out = {"ok": True, "result": getattr(module, name)(**args)}
    except Exception as exc:
        out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    print("\n@@NASKO@@" + json.dumps(out, default=str))
