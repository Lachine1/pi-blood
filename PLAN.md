# Porting Pi to Blood

Port the [Pi CLI and its runtime at v1.12.0](https://github.com/earendil-works/pi/tree/v1.12.0/packages/coding-agent) to a native `pi-blood` executable, starting on Linux/WSL. The first working build should run Pi’s own two-turn `read` scenario without starting Node, calling the TypeScript agent, or replaying a recorded answer.

Use the TypeScript source to port each algorithm and its tests. Keep the original executable as a reference in the test suite only. Pi Roam and Pi Durable are separate products, outside this CLI port.

## What the first build has to reproduce

I ran the original `@earendil-works/pi-coding-agent@1.12.0` in an isolated directory with Pi’s scripted `fauxProvider`. The provider requested `read`; Pi’s real tool opened `note.txt`. The next response came from the returned file contents. No live model was involved.

- `-p` printed `The brass key hangs beside the blue door.`
- `--mode json` produced 28 records, starting with a v3 session header and ending with `agent_end` then `agent_settled`.
- The saved session contained 8 records: a header, a model change, a thinking-level change and 5 linked messages. The messages matched the stream’s completed messages exactly.
- A separate `--mode rpc` run answered `get_state` successfully, without a session header.

A Blood 0.0.28 probe built with `BLOOD_CC=clang-19` parsed the event stream, saved session and RPC reply. This verifies the input formats, not a working port. `READ-CASE.json` contains the reduced trace. Counts apply to this fixture, not every run. The download includes the probe and reproduction steps.

**First acceptance test:** change the note, rerun both agents and require both final answers to change. Compare events and persisted messages independently. Saving the live event stream as session history would fail this test.

## Source and test map

Pin `earendil-works/pi` at `145f6b3a1f9239e82e587ad60a17290227ae1b55`. Keep the [MIT notice](https://github.com/earendil-works/pi/blob/v1.12.0/LICENSE) with translated code and check licenses on bundled assets. Freeze the model catalog separately: the release’s model data is generated, and the online catalog can change without a CLI release.

`PORT-MAP.csv` indexes 660 tracked `src/**/*.ts` files and 696 `test/**/*.test.ts` files across `schema`, `telemetry`, `ai`, `agent`, `coding-agent`, `tui`, `mcp` and `codemode`. These are file counts, not test counts. The map excludes assets, native helpers, catalog generators and test support files. Filter `start_here` by slice for the first files to read. The proposed areas are ownership hints, not a requirement to produce one Blood file per TypeScript file. Record the Blood destination and passing case before closing a row.

## Build order

Use one Blood workspace. Keep host operations behind `needs` services and supply live or test layers with `provide`. The agent should not need a terminal or network access to run the fixture. Start the provider and tool tracks in parallel once the message and tool contracts pass S1.

### S1. Port the formats and context projection

Start with `packages/ai/src/types.ts` and `packages/agent/src/types.ts`. Within `packages/coding-agent/src/`, port `core/messages.ts`, the pure functions in `core/session-manager.ts`, `modes/json-event.ts` and `modes/rpc/jsonl.ts`. Use tagged Blood enums with explicit `std.json` codecs. Preserve missing versus null fields, extension payloads, tool IDs and message roles. Port the schema coercion and validation rules used by tools.

**Pass:** load the v3 fixture, follow `parentId` from a chosen leaf and match Pi’s `buildSessionProjection`. Test a sibling branch, a context edit and a compaction at `firstKeptEntryId`. Split JSONL only at LF; accept CRLF and keep Unicode line separators inside strings.

### S2. Run one native tool turn

Translate `agent/src/agent-loop.ts` and `agent.ts`, then the parts of `AgentSession`, `read.ts` and `print-mode.ts` needed for the fixture. Port the scripted provider into the test harness. Feed it the tool’s actual result, not the expected transcript. Keep the session state under one owner; workers send typed events through bounded channels. Define extension interception points now.

**Pass:** reproduce the first case in print and JSON modes, then test missing files, an aborted turn and malformed arguments. An output-length cutoff must fail the truncated calls without executing them. Steering enters at a turn boundary; follow-ups wait until pending work finishes.

### S3. Make the headless CLI useful

Run two tracks against the S1 types:

- **Providers:** port `ai/src/api/openai-completions.ts` first for configurable OpenAI-compatible endpoints. Keep provider translation in Blood. Test streamed text, fragmented tool arguments, usage, cancellation and retry limits. Check Blood’s `http.HttpStream` with the AWS-LC TLS backend before sending credentials. If the transport falls short, isolate a libcurl binding behind the same interface. Never fall back to unverified TLS.
- **Tools:** add `bash`, `edit` and `write` alongside `read`, then the optional `grep`, `find` and `ls`. Port `edit-diff.ts`, `file-mutation-queue.ts` and truncation rules. Use `std.sys.spawn_io` with an owned process group for Bash. Preserve same-file mutation order and reap descendants on cancellation.

**Pass:** in a disposable repository, read a failing test, edit its implementation, run the test and report the result. Compare file bytes, exit status and tool results with Pi. Force parallel tools to finish in reverse order: completion events may follow completion order, but messages must retain call order. A sequential-only tool makes the entire batch sequential.

### S4. Restore sessions, resources and RPC

Port `session-manager.ts`, `agent-session.ts`, `core/compaction/` and `modes/rpc/` together. Cover continue, resume, fork, tree navigation, compaction, retries, model switches and legacy migrations. Resolve project trust before loading local resources. Add settings, context files, skills and prompt templates. Keep test homes separate from real Pi state.

**Pass:** open copies of each implementation’s output in the other, resume the same leaf and compare the next model request. `--no-session` writes no history. RPC correlates responses by ID; prompt acceptance is not completion. Keep stdout protocol-only. Test with a direct subprocess driver: the upstream `RpcClient` launches `node` even when given a custom `cliPath`.

### S5. Port the terminal experience

Translate `tui/src/` and `coding-agent/src/modes/interactive/` against the same session API. Use Blood’s `terminal` and `tui` for input and drawing, not for redefining Pi’s layout. Match fullscreen and regular modes, editor, keybindings, completion, markdown, diffs, tool output, pickers and themes.

**Pass:** send identical keystrokes and resizes through a pseudo-terminal and compare rendered cells, cursor and scrollback. Cover paste, CJK, emoji, cancellation and restoring the terminal after exit.

### S6. Close compatibility gaps explicitly

- Add OpenAI Responses, Anthropic and the remaining provider families with separate request/stream fixtures. Use app-owned OAuth registrations where required.
- Port MCP, package discovery, export, telemetry interfaces, sandboxed codemode and platform-specific helpers. Keep the codemode isolation boundary; do not replace it with unrestricted host execution.
- Keep ordinary operation Node-free. For existing TypeScript extensions, prototype an opt-in Node host for registrations, commands and hooks. Prove a blocked tool never runs and reload does not duplicate handlers. Synchronous custom renderers and in-process SDK callbacks need separate compatibility tests; CLI RPC alone cannot reproduce them.

**Release gate:** pin the Blood toolchain and `package.lock`, review capability and FFI grants, and run `blood check`, `blood test`, `blood lint` and a native build. Run the built binary with Node absent. Compare traces, file effects and terminal output against the pinned Pi release. Normalize generated timestamps, paths and IDs consistently. Preserve causal order, parent relationships, errors and tool payloads. Publish uncovered cases separately from passing ones.
