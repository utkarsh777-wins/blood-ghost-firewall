# Ghost

A local MCP stdio firewall in Anomaly Blood. Gate tool calls, replace detected secrets with reversible session tokens, and compare policies offline without running tools again.

## Build and demo

Tested on Fedora x86-64 with **blood 0.0.26 (#9278c48e, store vintage #33f2e756)** and Clang 23.1.8. The demo and integration suite use Python 3 with only the standard library.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version
blood build -o ghost

umask 077
demo=$(mktemp -d)
./ghost proxy --policy policy.json "$demo/live" -- python3 tests/mock.py < examples/demo.jsonl
./ghost inspect --tui --policy examples/changed.json "$demo/live"
```

Press **n** to jump to the first change. The alternate policy denies `echo` and approves one `delete` for `/work/sample`. The mock sees tokens. Only the configured response field restores the synthetic email and ID.

| Inspector key | Action |
|---|---|
| ↑ / ↓ or k / j | Select a timeline event |
| h / l | Page through the redacted request |
| n | Jump to the next changed decision marked * |
| q | Quit |

Use a terminal of at least 64 × 16 cells. Omit `--policy FILE` for the recorded timeline alone. Plain inspect, replay and diff work without a TTY.

```sh
./ghost inspect "$demo/live"
./ghost replay --policy examples/changed.json "$demo/live" > "$demo/alternate"
./ghost diff "$demo/live" "$demo/alternate"
```

Inspect prints JSON lines. Replay emits a checksummed journal. Always choose a separate output file. Diff compares ordered calls, masking flags and decisions, ignoring timing and transport status.

## Architecture

1. **Frame and validate.** [main.blood](main.blood) reads LF-delimited UTF-8 from the client and one persistent child. [wire.blood](wire.blood) uses mcp.JsonObject and std.json, rejects duplicate keys and checks response IDs. Frames are limited to 1 MiB including LF. Malformed frames terminate the session.
2. **Mask and decide.** [redact.blood](redact.blood) merges overlapping regex matches into deterministic tokens. [policy.blood](policy.blood) checks the masked request. Only allowed or approved calls reach the child. Responses can restore only current-request tokens at exact configured result pointers.
3. **Record and replay.** [audit.blood](audit.blood) creates an exclusive single-writer log. A pending record precedes dispatch. Inspect combines it with completion or shows the interrupted call. Each record includes a masked request, decision, redaction flag, status, UTC timestamp, monotonic offset and latency. The chained Adler-32 detects accidental corruption without authenticating the log or detecting removal of complete trailing records. This append-only format also streams to stdout without SQLite snapshots or transactions.
4. **Inspect.** [inspector.blood](inspector.blood) computes alternate decisions in order using the same policy engine and recorded offsets. Navigation and headless rendering are separate from the pkg/tui terminal loop. Replay cannot recover secrets or evaluate how different patterns would have masked the original input.

## Policy schema

All top-level fields in [policy.json](policy.json) are required. Unknown top-level fields, duplicate members, invalid regexes and malformed roots or return paths are rejected. Keep the policy under operator control.

| Field | JSON type | Meaning |
|---|---|---|
| allow, deny | string arrays | Exact tool names. Deny wins. Unlisted tools are blocked. |
| destructive | string array | Operator classification of every mutating tool. |
| read_only | boolean | Block all classified destructive calls, including approved ones. |
| require_approval | boolean | Require a matching ticket for destructive calls. |
| approvals | object array | One use per entry per session. Match name and exact arguments, including object order and number spelling. Omitted arguments match null. Masked arguments cannot consume tickets. |
| prefixes | string array | Absolute POSIX roots, with no trailing slash except for /. Match whole path components. |
| path_keys | string array | Additional exact argument names. Nested keys ending in path or paths are always checked case-insensitively, including lists. |
| calls, per_minute | unsigned integers | Total and trailing 60-second dispatch limits. Zero blocks all tool calls. Failed dispatches count. Protocol control frames and blocked attempts are free. |
| patterns | string array | Extra pkg/regex expressions for decoded strings. Patterns matching empty input are rejected. |
| returns | string array | Exact JSON Pointers below /result/, with zero-based indices and ~0 and ~1 escapes. Use [] to disable restoration. |

[examples/changed.json](examples/changed.json) shows a one-use approval. Restarting reissues tickets. Clients cannot grant approval.

## Operating limits

- Launch with `ghost proxy --policy FILE NEW_LOG -- PROGRAM [ARGS...]`. Use trusted absolute paths, private directories and a restricted environment. The child inherits the environment and OS permissions. Stderr from the child is discarded. Filesystem, clock, process and stdio access use Blood services.
- The serial protocol supports initialize, notifications/initialized, ping, server/discover, tools/list and tools/call. Listing does not filter tool visibility. Upstream notifications are read during an exchange. No batches, server requests, idle delivery or concurrent cancellation. Each upstream read has a 30-second timeout. There is no whole-call deadline. Blood 0.0.26's pkg/http requires unaudited tls and tls.io dependencies, so transport stays local to stdio.
- Paths are lexical. Symlinks, upstream decoding, embedded commands and unnamed path fields need separate controls. Relative paths, dot segments, NULs, backslashes and masked paths are blocked.
- Detection covers common API key formats, emails, bearer credentials, private key headers through the field end and common credential fields. Dense matches can mask a whole field. Encoded, numeric, split or unrecognized secrets may escape detection. Treat logs as sensitive. The vault stays in memory. Client strings with the reserved `<<GHOST_` prefix and keys matching secret patterns are rejected.

## Verification

```sh
blood check
blood test
blood lint
blood test --seeds 100 -k 'secret spans'
python3 tests/cli.py
```

The pkg/verify model checks the dispatch predicate with approval enabled, a three-call cap and 16 action combinations across four states and 64 transitions. Its proof excludes parsing, tool classification and OS behavior. Shrinking Tape tests cover concealment, idempotence and restoration. Tests also exercise headless tui.TestApp navigation, fragmented and oversized frames, malformed policy files, journal integrity and real subprocesses.

**Compiler notes.** The build host needed a user-local Clang launcher for extracted Fedora RPMs. A standard Clang installation needs no launcher. Version 0.0.26 uses exported regex.find_at and regex.is_match functions, explicit slice clones across mutable vault calls, and same-line postfix catch. Run Blood commands sequentially to avoid superseding a pending VM verdict. The manifest explicitly grants terminal FFI for pkg/tui.
