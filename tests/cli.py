"""Smoke-test the compiled CLI from the project root using only Python's stdlib."""
import json
import pathlib
import subprocess
import tempfile


def invoke(*args, stdin="", ok=True):
    run = subprocess.run(["./ghost", *args], input=stdin, text=True,
                         capture_output=True, timeout=15)
    assert (run.returncode == 0) == ok, (run.returncode, run.stderr)
    return run.stdout


with tempfile.TemporaryDirectory() as tmp:
    session = pathlib.Path(tmp, "session.log")
    new = pathlib.Path(tmp, "changed.json")
    second = pathlib.Path(tmp, "run.log")
    frames = [
        {"id": "start", "method": "initialize"},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": {
            "name": "echo", "arguments": {"text": "demo@example.net ID-12345"}}},
        {"id": 3, "method": "tools/call", "params": {
            "name": "delete", "arguments": {"path": "/work/sample"}}},
    ]
    data = "".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in frames)
    cmd = ["proxy", "--policy", "policy.json", session, "--", "python3", "tests/mock.py"]
    output = invoke(*cmd, stdin=data)
    replies = [json.loads(line) for line in output.splitlines()]
    assert replies[0]["id"] == "start"
    assert replies[2]["result"]["content"][0]["text"] == "demo@example.net ID-12345"
    assert "@" not in replies[2]["result"]["other"]
    assert replies[3]["error"]["message"] == "approval_required"
    invoke(*cmd, stdin=data, ok=False)
    assert "@" not in session.read_text() and "ID-12345" not in session.read_text()
    inspected = invoke("inspect", session)
    assert len(inspected.splitlines()) == 4
    second.write_text(invoke("replay", "--policy", "policy.json", session))
    assert not invoke("diff", session, second)
    policy = json.loads(pathlib.Path("policy.json").read_text())
    policy.update(deny=["echo"], approvals=[frames[-1]["params"]])
    new.write_text(json.dumps(policy))
    second.write_text(invoke("replay", "--policy", new, session))
    changes = invoke("diff", session, second)
    assert "3 + deny" in changes and "4 + approve" in changes
    second.write_text(session.read_text().splitlines(keepends=True)[0])
    assert json.loads(invoke("inspect", second))["status"] == "pending"
    second.write_text(session.read_text()[:-1])
    invoke("inspect", second, ok=False)
    print("CLI round-trip, policy change, pending dispatch and truncation checks passed")

    # Exercise the actual pipe reader across many OS reads, including a partial EOF.
    limit = 1024 * 1024
    base = '{"jsonrpc":"2.0","id":42,"method":"tools/call","params":{"name":"blocked"}}'
    exact = base + " " * (limit - len(base) - 1) + "\n"
    for name, frame, valid in [("exact", exact, True), ("large", " " + exact, False),
                               ("partial", base, False)]:
        path = pathlib.Path(tmp, name)
        reply = invoke("proxy", "--policy", "policy.json", path, "--", "python3",
                       "tests/mock.py", stdin=frame, ok=valid)
        if valid:
            assert json.loads(reply)["id"] == 42
        else:
            assert not reply and not path.read_bytes()

    invalid = pathlib.Path(tmp, "invalid.json")
    invalid.write_text('{"calls":-1}')
    unused = pathlib.Path(tmp, "unused")
    invoke("proxy", "--policy", invalid, unused, "--", "python3", "tests/mock.py", ok=False)
    assert not unused.exists()
    print("Pipe boundary, partial EOF and invalid policy checks passed")

    peer = """
import sys, time
sys.stdin.buffer.readline()
for part in [b'{"jsonrpc":"2.0","id":7,"result":{"text":"', bytes([0xe9]),
             bytes([0x9b, 0xaa]), b'"}}', bytes([10])]:
    sys.stdout.buffer.write(part)
    sys.stdout.buffer.flush()
    time.sleep(0.01)
"""
    reply = invoke("proxy", "--policy", "policy.json", pathlib.Path(tmp, "fragment"),
                   "--", "python3", "-c", peer,
                   stdin='{"jsonrpc":"2.0","id":7,"method":"ping"}\n')
    assert json.loads(reply)["result"]["text"] == "雪"
    print("Fragmented upstream UTF-8 response passed")
