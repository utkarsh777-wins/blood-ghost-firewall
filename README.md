# Ghost

A local newline-delimited MCP firewall written in Anomaly Blood. One invocation starts one upstream child, owns one in-memory token vault and creates one journal. It needs no network service.

## Build and exercise

Tested on x86-64 Fedora Linux with **blood 0.0.26 (#9278c48e, store vintage #33f2e756)**, Clang 23.1.8 and Python 3 for the mock and CLI tests. The Blood installer and compiler require network access for the initial toolchain and package fetch.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version
blood check
blood test
blood lint
blood build -o ghost
python3 tests/cli.py
blood test --seeds 100 -k 'secret spans'
```

The root manifest and lockfile pin the first-party packages to the compiler release. The build host lacked Clang, so I extracted Fedora's clang and clang-libs RPMs under the user account and put a launcher on PATH that sets LD_LIBRARY_PATH. A normal Clang installation needs no launcher. Version-specific details include using the exported regex.find_at and regex.is_match functions, cloning slices passed alongside mutable vault state to satisfy the ownership checker, and keeping postfix catch on the expression line. A concurrent Blood command superseded one VM sweep's verdict. Run the commands sequentially. No daemon, crypto or TLS package is involved.

## Use

Configure the MCP client to launch the binary with the following arguments. Use an absolute executable path and trusted working directory in deployment. The upstream inherits the environment. Give it only the environment and OS permissions it needs. Use a private directory, a fresh journal filename and restrictive umask.

```sh
umask 077
./ghost proxy --policy policy.json session.log -- /absolute/path/to/server arg1
./ghost inspect session.log
./ghost replay --policy changed.json session.log > run-b.log
./ghost diff session.log run-b.log
```

The proxy reserves stdout for JSON-RPC. Errors on stderr are generic and upstream stderr is discarded. Inspect prints one JSON event per line. Replay emits a checksummed run to stdout without starting an upstream. Diff compares ordered calls, redaction flags and decisions, ignoring timing and transport status. Equal runs produce no output. Never redirect replay onto its input.

### Policy

Start with [policy.json](policy.json). Supply every field. Treat the file and upstream tool definitions as trusted. Review each allowed tool before use.

* Only names in `allow` can run. `deny` wins. Classify every mutating tool in `destructive`. Read-only mode blocks that set even with approval. Tool semantics are supplied by the operator.
* With `require_approval`, each destructive dispatch consumes one matching entry in `approvals` per session. For example, use `[{"name":"delete","arguments":{"path":"/work/sample"}}]`. Matching uses the exact redacted arguments tree, including property order and number spelling. An omitted argument object matches null. Placeholder-bearing arguments cannot consume an approval. The client cannot approve itself. Restarting with the same file reissues tickets.
* `prefixes` are absolute POSIX roots without trailing slashes except for `/`. The root itself and descendants match at component boundaries. Nested keys ending in path or paths (case-insensitive), and exact additional names in `path_keys`, accept strings or lists of paths. Relative paths, dot segments, backslashes, NULs and masked paths fail closed. This is a lexical check. Symlinks, decoding performed upstream, embedded shell commands and unnamed path fields require separate controls.
* `calls` limits total dispatched tool calls. `per_minute` limits the trailing 60 seconds by monotonic time. Zero blocks all. Blocked attempts and protocol control frames consume no tool budget. A failed dispatch still consumes its slot.
* `patterns` adds regexes for decoded string values. Built-ins cover email addresses, bearer credentials, common prefixed API keys, API key assignments and private key headers through the end of the field. Common credential fields including api_key and password are masked as a whole on requests. Custom patterns must compile and cannot match the empty input. Overlaps are merged, adjacent spans remain reversible and dense matches may mask the whole field. Raw values never enter the journal for detected spans. Detection is pattern-based and cannot recognize arbitrary secrets, numeric credentials, encoded blobs or fragments split across fields. Treat logs as sensitive.
* `returns` lists exact JSON Pointers below `/result/`, with zero-based array indices and standard ~0 and ~1 escapes. Default to an empty list for untrusted exchanges. The example restores only the first content item's text. Only tokens issued in the current request may resolve. Token numbers are deterministic within a session and can repeat in another session. The vault never leaves memory and is discarded at exit. Client strings using the reserved `<<GHOST_` prefix, duplicate object keys and sensitive object keys are rejected. A masked request ID is denied.

### Protocol and journal boundaries

The bundled mcp.JsonObject validates frames. std.json preserves arbitrary payloads without invoking mcp.Session's local server handlers. The proxy serializes initialize, notifications/initialized, ping, server/discover, tools/list and tools/call. Listing is forwarded unchanged apart from redaction. Other client methods are denied. Upstream notifications are read while awaiting a matching response. Server-initiated requests, asynchronous idle delivery, concurrent cancellation and batches are unsupported. Invalid or ambiguous frames terminate the session before further dispatch. Frames are capped at 1 MiB including LF with a 30-second upstream read timeout per read. There is no whole-call deadline or process sandbox.

Filesystem, stdio, clock and process access are explicit Blood services wired at the root. Tests substitute an in-memory filesystem, fixed clock and captured client stdio while talking to a real Python subprocess. The child is aborted on session exit.

An exclusive, sequential journal fits the single-writer session and replay-to-stdout workflow. This avoids bsqlite's database snapshot, catalog and transaction lifecycle. Each line contains a decimal chained Adler-32, a tab and compact JSON. Dispatch writes a pending record before transport, then a completion. Inspect collapses pairs, keeping an interrupted final pending record. Events include UTC nanoseconds, monotonic elapsed time, latency, the masked request, redaction flag, decision and status. No response bodies or vault are recorded. The checksum detects accidental corruption. It provides no authentication, durable sync or protection against removal of complete trailing records.

Replay evaluates the recorded masked calls at their original offsets against a fresh policy and budget. Changes to detection patterns and return paths cannot reconstruct or rescan original secrets. A replayed approval is a hypothetical decision. No upstream side effects occur.

### Verification scope

[verification_tests.blood](verification_tests.blood) uses pkg/verify to exhaust the production gate and dispatch predicate with approval mode enabled, a three-call cap and all 16 combinations of denial, destructive classification, approval and throttling. The test requires a Proved verdict, four reachable states and 64 transitions. This proves the finite abstraction, excluding parsing, classification, operating system and upstream behavior. The shrinking std.Tape test generates adjacent and overlapping synthetic secrets and checks concealment, idempotence and exact restoration. [session_tests.blood](session_tests.blood) covers policy, replay, corruption and stdio. [tests/cli.py](tests/cli.py) exercises the built executable.
