"""Dump Blender MCP Pro tool catalog (name, description, JSON schema, annotations) as JSON.

Run inside the blender-mcp-pro venv:
  .venv\\Scripts\\python.exe scripts\\dump-blender-tools.py out.json
"""
import asyncio
import json
import os
import sys


def to_plain(value):
    if value is None:
        return None
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "dict"):
        return value.dict()
    return value


def main() -> int:
    out_path = sys.argv[1] if len(sys.argv) > 1 else "blender-tools.json"
    from blender_mcp_pro import tools  # noqa: F401  registers all tools
    from blender_mcp_pro.server import mcp

    listed = sorted(asyncio.run(mcp.list_tools()), key=lambda t: t.name)
    items = []
    for t in listed:
        schema = getattr(t, "inputSchema", None) or getattr(t, "input_schema", None) or {}
        ann = to_plain(getattr(t, "annotations", None))
        items.append({
            "name": t.name,
            "description": (t.description or "").strip(),
            "input_schema": schema,
            "annotations": ann,
        })
    payload = {
        "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "source_root": os.path.dirname(os.path.dirname(os.path.abspath(tools.__file__))),
        "count": len(items),
        "tools": items,
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(f"wrote {out_path}: {len(items)} tools")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
