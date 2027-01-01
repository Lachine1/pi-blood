# Pi in Blood

This is an independent native Linux port of [Pi v1.12.0](https://github.com/earendil-works/pi/tree/v1.12.0/packages/coding-agent). The executable runs the agent loop, streams model responses, executes tools and writes Pi v3 session files. It does not launch the original Pi program. Node is optional for loading a trusted local extension.

**Preview, not a drop-in replacement.** [What works and what differs](docs/COVERAGE.md) lists tested behavior, including terminal differences. [The port plan](PLAN.md) describes the longer-term target.

## Try it without an API key

Download [the Linux preview and checksum](https://github.com/Lachine1/pi-blood/releases/tag/v0.1.3). Select `pi-blood-0.1.3-linux-x86_64.tar.gz`, not GitHub’s source-only archive. If you cloned this repo, [build from source](#build-and-verify) instead.

The archive includes source and a Linux x86-64 executable. The prebuilt binary needs glibc 2.36 or newer (or a compatible backport with `GLIBC_ABI_DT_RELR`) and the OpenSSL build of libcurl 7.85 or newer (`libcurl.so.4` with `CURL_OPENSSL_4`). These are ELF requirements, not a test on every distribution. Extract the archive and run these commands from the `pi-blood` directory.

```sh
sha256sum --check --quiet SHA256SUMS
./out/pi-blood --version
(cd examples/read-note && ../../out/pi-blood --no-approve --no-mcp --no-session \
  --model portfixture/offline --tools read -p 'Read note.txt and quote its contents.')
```

The example prints `The brass key hangs beside the blue door.` Change `examples/read-note/note.txt` and the answer changes. `portfixture/offline` is a scripted test provider. It asks the real `read` tool for `note.txt` and returns that result. It is **not** a local LLM. `--offline` alone does not prevent normal model inference.

## Performance against Pi 1.12.0

These results are for **0.1.2**, the release that switched from polling to waiting for events. Linux recorded **zero CPU ticks** in 12 idle windows before and after tool use. Fullscreen idle memory was 10.93 MiB for Blood and 113.51 MiB for Pi.

| Median, 20 paired runs | Pi 1.12.0 | pi-blood 0.1.2 |
|:--|--:|--:|
| First fullscreen frame | 225.69 ms | 6.57 ms |
| Launch, read a file and exit (`-p`) | 257.67 ms | 8.62 ms |
| Enter to reply in the open editor | 77.79 ms | 9.59 ms |
| Key redraw after a 60 ms pause | 4.73 ms | 0.76 ms |
| Key redraw immediately after a frame | 0.93 ms | 0.50 ms |
| Window resize | 5.70 ms | 0.94 ms |

Both programs used the same Linux VM, loopback service and real file. The terminal timings measure output reaching a fullscreen pseudo-terminal, not display refresh or model speed. [See the idle measurements, raw samples, quartiles and rerun commands](https://github.com/Lachine1/pi-blood/tree/v0.1.2/benchmarks).

## Use a model

Set the provider key in your environment, outside shell history and the project. From a project directory, use the absolute path to the executable. The examples below assume you extracted the archive in your home directory.

```sh
~/pi-blood/out/pi-blood --list-models
~/pi-blood/out/pi-blood --model openai/gpt-4.1 --no-approve --tools read,ls,grep,find
~/pi-blood/out/pi-blood --model anthropic/claude-sonnet-4-6 --tools read -p 'Explain README.md.'
~/pi-blood/out/pi-blood --mode json --no-session --tools read -p 'Review README.md.'
~/pi-blood/out/pi-blood --mode rpc --no-session
```

- **OpenAI:** `OPENAI_API_KEY`. `openai/gpt-4o-mini` and `openai/gpt-4o` default to Chat Completions. Other pinned OpenAI models use Responses. `--api openai-completions` and `--api openai-responses` override that selection.
- **Anthropic:** `ANTHROPIC_API_KEY`; use an `anthropic/` model. The Messages adapter accepts the official origin or explicit loopback for local tests.
- **Compatible services:** configure a paired `PROVIDER_BASE_URL` and `PROVIDER_API_KEY`, substituting the uppercase provider name, or use a separate provider in the agent directory's `models.json`. Use an API root, not a full operation URL. A CLI-only `--base-url` change does not forward stored credentials to a new destination. HTTPS verification is mandatory except for loopback HTTP. Redirects and proxy environment variables are disabled in the transport.

The 477 local catalog entries are metadata from the pinned Pi release, not a guarantee that a model still exists or that an account can use it. No paid inference was used to test this build.

## Tools, permissions and extensions

**This is not a sandbox.** The default `read`, `bash`, `edit` and `write` tools use your OS permissions. Bash can access your environment. Use `--no-tools` or a narrow `--tools` list. Cancellation stops further work but cannot roll back filesystem changes. Check the file before retrying a write interrupted in progress.

Project trust controls discovery of local settings, prompts, skills and instructions, not the filesystem or shell. Pass `--no-approve` to ignore those resources. Only use `--approve` with a project you trust.

The startup list includes user skills from your agent directory and `~/.agents/skills`, even outside a trusted project. With a file reader enabled, the system prompt includes eligible names, descriptions and paths, not the skill bodies. Use `--no-skills` to skip automatic discovery. Explicit `--skill PATH` still works.

- `--tools read,ls,grep,find` enables the read/search set. `grep` needs `rg`. `find` walks directories natively.
- `-e /absolute/path/to/extension.ts` runs trusted local TypeScript or `.mjs` code with a separate Node process. Keep `out/pi-extension-host.mjs` beside the executable. The host was tested with Node 22.24.0. `--no-extensions` disables discovery, not explicit `-e` paths. This build never discovers extensions automatically. `/reload` reloads the explicit extensions. See [the supported subset](docs/COVERAGE.md#extensions-and-mcp).
- MCP is opt-in. Set `PI_BLOOD_MCP_CONFIG` to an absolute path to a trusted JSON file containing `mcpServers`. Each local stdio server specifies `command` and optionally an `args` array, `cwd` and `timeout` in seconds. No shell expansion or inherited environment. `--no-mcp` disables it. This build deliberately applies `--tools` as an allowlist to MCP too.

## Interaction and sessions

`--tui-mode fullscreen` uses the alternate buffer. `--tui-mode regular` runs inline so you can scroll back through shell output. The default `system` theme uses the foreground, background and palette reported by the terminal. Without a background reply it uses ANSI colors and faint text. Choose `--use-theme light` or `--use-theme dark` for fixed colors. The tab title uses the directory name and, if set, the session name. The footer shortens home paths to `~` and shows the branch of an ordinary Git checkout at startup, followed by the session name if set.

Ctrl+O expands tool output and startup details. Ctrl+T toggles thinking blocks. Ctrl+P cycles models at the current provider and endpoint. Enter during a run steers; Alt+Enter or Ctrl+Q queues a follow-up. Escape aborts and puts queued text back in the editor. Ctrl+D exits from an empty editor. Type `/hotkeys` for local shortcuts or run `pi-blood --help` for CLI options.

**`/help` goes to the model** unless a loaded command handles it. It can incur a charge. The footer uses reported token counts when available and estimates context usage from messages when a turn fails. The model, context limit and path reflect your current settings and directory, not the upstream Pi installation.

To use the terminal's own cursor and a wider editor margin, merge these fields into your agent's `settings.json`:

```json
{
  "showHardwareCursor": true,
  "editorPaddingX": 2,
  "outputPad": 1,
  "quietStartup": "header"
}
```

`editorPaddingX` accepts 0–3 columns. `outputPad` is 0 or 1. With `quietStartup` set to `true` the header is hidden; `"header"` keeps the header but hides the resource list. `--verbose` overrides both. `hideThinkingBlock` sets the initial thinking visibility. Set `PI_HARDWARE_CURSOR=1` for a hardware cursor when the setting is absent. If a multiplexer misreports color support, `PI_TRUE_COLOR=0` forces the 256-color palette and `PI_TRUE_COLOR=1` forces RGB.

`!command` runs Bash. `!!command` keeps the command and output out of model context **but still records both in the session**. While the agent is busy, it rejects both kinds of Bash commands rather than sending them to the model. If Escape restores queued messages over an unsent Bash draft, Ctrl+_ recovers the draft separately. A long command streams output into one card. When the output is truncated, the card shows the path to the private file or the reason it could not be saved.

- `-p` prints just the last answer. Quoted positional prompts are separate turns. `@file` and stdin are part of the first prompt.
- `--mode json` emits LF-delimited events starting with a session header. The session file holds completed entries, not streaming deltas.
- `--mode rpc` accepts a JSON object per line with an optional string ID. A `prompt` response with `disposition: started` is acceptance, not completion. Wait for `agent_settled`. A command with `disposition: handled` need not start an agent run.
- If automatic compaction fails or is cancelled before inference, RPC reports `compaction_end` followed by `agent_settled`. The pending prompt is not sent. Inspect `errorMessage` and `aborted` before retrying. Manual `compact` instead ends with a response bearing the original command ID.
- Use `--continue`, `--resume`, `--session PATH`, `--fork PATH` or `--no-session`. The default agent directory is `~/.pi-blood/agent`, separate from Pi. `--agent-dir` or `PI_CODING_AGENT_DIR` changes it. Use `--session-dir` for a specific log directory. Test interoperability on copies, not original sessions.
- `/compact` asks the provider for a tool-free summary. `/export FILE.html` writes a private standalone HTML transcript. The visible conversation is the active branch. The embedded Pi `session-data` includes the complete log, other branches, system instructions and tool results. Check it before sharing.

## Build and verify

Build from the project root with Blood **0.0.28**, Clang 19 and libcurl development headers. Rebuilding replaces the packaged binary, so verify the original checksums first. The integration tests use Linux, Python 3, Bash, ripgrep and tmux. `strace` adds a process check. The full suite includes Node-based extension tests; the upstream comparison also needs a separate installation of `@earendil-works/pi-coding-agent@1.12.0`.

```sh
bash scripts/build.sh --release
bash scripts/check.sh                       # native CLI, no Node or account needed
bash scripts/check.sh --extension           # also check the optional host
bash scripts/check.sh --build --reference /absolute/path/to/pi
python3 -B scripts/port_map.py
```

The strict terminal comparison needs `fd` or `fdfind` because upstream checks for that command. It is not a runtime dependency of Blood. `scripts/check.sh --reference …` reports a skip if neither is available. To require the comparison, run it directly:

```sh
python3 -B tests/render_compare.py out/pi-blood --reference /absolute/path/to/pi --fd /absolute/path/to/fd
python3 -B tests/startup_compare.py out/pi-blood --reference /absolute/path/to/pi --fd /absolute/path/to/fd
# Optional: GTK 3, VTE 0.80+ with Python GI bindings and Xvfb
xvfb-run -a -s '-screen 0 2200x1440x24 -nolisten tcp' python3 -B tests/vte_startup.py out/pi-blood --reference /absolute/path/to/pi --fd /absolute/path/to/fd
```

See `UPSTREAM` for pinned inputs, `LICENSE` and `NOTICE.md` for attribution. The TypeScript files under `tests/oracle` are test-only. Nothing in the build fetches Pi or provider data.
