"""A small MCP server for tests/test_mcp.py: real messages over a real pipe. Its first argument says how it behaves."""

import json
import os
import subprocess
import sys
import time

how = sys.argv[1] if len(sys.argv) > 1 else ""


def send(message):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
    sys.stdout.flush()


TOOLS = [
    {"name": "add-note", "description": "Keep a note.\nSecond line.", "inputSchema": {
        "$schema": "x", "type": "object", "required": ["text"],
        "properties": {"text": {"type": "string", "description": "The note"},
                       "tags": {"type": ["array", "null"], "items": {"type": "string"}},
                       "where": {"anyOf": [{"type": "null"}, {"type": "integer"}], "description": "Page"}}}},
    {"name": "environment", "inputSchema": {"type": "object"}},
    {"name": "slow", "description": "Never answers"},
    {"name": "broken", "description": "Reports a problem"},
    {"name": "die", "description": "Ends the program"},
]

if how == "fails":
    print("Error: the key is missing", file=sys.stderr)
    sys.exit(1)
if how == "silent":
    time.sleep(60)
if how == "child":                         # something it started, which must not outlive it
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    open(sys.argv[2], "w").write(str(child.pid))

print("a line that is not a message", flush=True)
for line in sys.stdin:
    message = json.loads(line)
    method, number, params = message.get("method"), message.get("id"), message.get("params") or {}
    if method == "initialize":
        send({"id": "ask", "method": "ping"})
        send({"id": number, "result": {"protocolVersion": "1999-01-01" if how == "old" else params["protocolVersion"],
                                       "capabilities": {"tools": {}}, "serverInfo": {"name": "test"}}})
    elif method == "tools/list" and not params.get("cursor"):
        listed = TOOLS[:2]
        if how == "many":
            listed = [{"name": f"tool{n}", "description": "long words " * 100} for n in range(60)]
        send({"id": number, "result": {"tools": listed, "nextCursor": "more"}})
    elif method == "tools/list":
        send({"id": number, "result": {"tools": [] if how == "many" else TOOLS[2:]}})
    elif method == "tools/call":
        name, arguments = params["name"], params["arguments"]
        if name == "add-note":
            send({"id": number, "result": {"content": [{"type": "text", "text": f"kept: {arguments['text']}"},
                                                       {"type": "image", "data": "", "mimeType": "image/png"}]}})
        elif name == "environment":
            send({"id": number, "result": {"content": [], "structuredContent": sorted(os.environ)}})
        elif name == "broken":
            send({"id": number, "result": {"isError": True, "content": [{"type": "text", "text": "no such page"}]}})
        elif name == "die":
            print("out of paper", file=sys.stderr, flush=True)
            sys.exit(3)
    elif number is not None and method:
        send({"id": number, "error": {"code": -32601, "message": "unknown"}})
