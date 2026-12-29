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
