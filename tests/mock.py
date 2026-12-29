"""Stateful newline MCP peer. Reject unexpected dispatches and raw fixture values."""
import json
import sys

ready = False
for line in sys.stdin:
    request = json.loads(line)
    method = request["method"]
    if method == "initialize":
        result = {"protocolVersion": "2025-11-25", "capabilities": {"tools": {}},
                  "serverInfo": {"name": "mock", "version": "1"}}
    elif method == "notifications/initialized":
        ready = True
        continue
    elif method == "tools/call":
        assert ready and request["params"]["name"] == "echo"
        text = request["params"]["arguments"]["text"]
        assert "@" not in text and "ID-" not in text and "GHOST_" in text
        print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message",
                          "params": {"data": "server@example.org"}}), flush=True)
        result = {"content": [{"type": "text", "text": text}], "other": text}
    else:
        raise ValueError("unexpected dispatch")
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
