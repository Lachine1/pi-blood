# Pi 1.12.0 vs. pi-blood 0.1.1

On this WSL2 machine, pi-blood drew its first fullscreen frame in **5.68 ms** versus **279.31 ms** for Pi and used **90.4% less idle RSS**. The tradeoff was redraw latency: Pi responded sooner to back-to-back keys and resizes in every paired fullscreen and inline run with the default CPU settings.

A new `-p` process reading a file and returning the result took 10.68 ms in Blood and 309.04 ms in Pi. With the editor already open, Enter-to-reply was much closer: 45.03 ms versus 87.14 ms. **These are local application timings, not LLM inference times.** The same loopback service asked both agents to read the file and checked their results.

[Run it yourself](#how-to-reproduce-it) · [Default samples](results/0.1.1-default.json) · [Single-CPU samples](results/0.1.1-single.json) · [Measurement code](run.py)

## Four logical CPUs, default workers

Each cell shows the **median [25th–75th percentile]** across 20 fresh processes. Repeated events within a process first reduce to one median for that process. Change is `100 × (Blood median / Pi median − 1)`, calculated before rounding. Negative means less time, memory or output. The last column counts pairs where the Blood value was strictly lower. Output size alone does not measure rendering speed.

| Measurement | Pi 1.12.0 | pi-blood 0.1.1 | Change | Blood lower |
|:--|--:|--:|--:|--:|
| `--version`: elapsed (ms) | 199.35 [192.32–221.28] | 5.29 [4.89–6.30] | -97.3% | 20/20 |
| `--version`: CPU time (ms) | 248.24 [241.12–267.36] | 5.11 [4.76–5.96] | -97.9% | 20/20 |
| `-p` read: elapsed (ms) | 309.04 [304.05–343.31] | 10.68 [10.34–11.47] | -96.5% | 20/20 |
| `-p` read: CPU time (ms) | 392.02 [370.52–422.20] | 8.95 [8.62–9.10] | -97.7% | 20/20 |
| RPC: launch to state (ms) | 242.48 [235.14–262.54] | 6.08 [5.67–6.27] | -97.5% | 20/20 |
| RPC: warm state (µs) | 99.47 [89.83–119.64] | 50.22 [47.13–65.88] | -49.5% | 20/20 |
| RPC: prompt to settled (ms) | 64.91 [61.87–71.41] | 3.95 [3.86–4.39] | -93.9% | 20/20 |
| Fullscreen: first frame (ms) | 279.31 [262.54–316.65] | 5.68 [5.28–6.24] | -98.0% | 20/20 |
| Fullscreen: idle RSS (MiB) | 113.36 [112.48–113.71] | 10.85 [10.79–10.91] | -90.4% | 20/20 |
| Fullscreen: paced key (ms) | 1.82 [1.66–2.08] | 0.19 [0.17–0.22] | -89.8% | 20/20 |
| Fullscreen: back-to-back key (ms) | 0.74 [0.66–0.88] | 40.48 [40.46–40.51] | +5,368.7% | 0/20 |
| Fullscreen: Unicode paste (ms) | 16.46 [14.98–17.85] | 0.17 [0.15–0.18] | -99.0% | 20/20 |
| Fullscreen: resize (ms) | 2.83 [2.58–3.03] | 49.99 [32.92–65.58] | +1,664.0% | 0/20 |
| Fullscreen: Enter to reply (ms) | 87.14 [84.91–98.18] | 45.03 [44.68–45.39] | -48.3% | 20/20 |
| Fullscreen: post-reply RSS (MiB) | 120.60 [120.40–121.16] | 14.39 [14.34–14.43] | -88.1% | 20/20 |
| Fullscreen: terminal output (KiB) | 18.18 [18.18–18.31] | 10.29 [10.29–10.29] | -43.4% | 20/20 |
| Inline: first frame (ms) | 273.01 [266.83–322.63] | 5.80 [5.32–6.93] | -97.9% | 20/20 |
| Inline: idle RSS (MiB) | 112.88 [112.29–115.19] | 10.84 [10.78–10.91] | -90.4% | 20/20 |
| Inline: paced key (ms) | 1.45 [1.33–1.68] | 0.19 [0.16–0.21] | -87.0% | 20/20 |
| Inline: back-to-back key (ms) | 0.57 [0.52–0.65] | 40.47 [40.46–40.49] | +7,034.8% | 0/20 |
| Inline: Unicode paste (ms) | 16.55 [15.97–17.73] | 0.17 [0.16–0.19] | -99.0% | 20/20 |
| Inline: resize (ms) | 2.43 [2.09–2.63] | 50.79 [38.96–65.90] | +1,991.7% | 0/20 |
| Inline: Enter to reply (ms) | 86.89 [84.37–89.33] | 44.97 [44.67–45.27] | -48.2% | 20/20 |
| Inline: post-reply RSS (MiB) | 120.35 [119.96–120.82] | 14.38 [14.36–14.45] | -88.1% | 20/20 |
| Inline: terminal output (KiB) | 18.23 [18.23–19.30] | 11.17 [11.17–11.17] | -38.7% | 20/20 |

## Why input cadence matters

With a 60 ms pause before each key, Blood drew the new fullscreen draft in 0.19 ms versus Pi’s 1.82 ms. When the next key arrived immediately after the preceding frame, Blood took 40.48 ms versus 0.74 ms. Fullscreen resize took 49.99 ms versus 2.83 ms. The same pattern appears in inline mode.

The fast-key result is consistent with the [40 ms idle poll](https://github.com/Lachine1/pi-blood/blob/v0.1.1/pkg/pi/main.blood#L62-L63) and [16 ms minimum redraw interval](https://github.com/Lachine1/pi-blood/blob/v0.1.1/pkg/pi/input.blood#L23-L35). If input arrives just after a frame, the editor can defer the draw and then [wait for input again](https://github.com/Lachine1/pi-blood/blob/v0.1.1/pkg/pi/input.blood#L101-L113). It checks the window size at most once every 100 ms during normal redraws. These are the first places to test a scheduling change; the measurements do not isolate CPU rendering cost.

## One-CPU check

Both programs ran on logical CPU 2, with `UV_THREADPOOL_SIZE`, `OMP_NUM_THREADS` and `BLOOD_JOBS` set to `1`. The harness and local service ran on CPU 0. This changes affinity and worker settings together. The direction of every median difference stayed the same. Fullscreen startup was 370.24 ms for Pi and 6.63 ms for Blood, while Blood still took 40.45 ms for a back-to-back key.

<details>
<summary>All single-CPU results</summary>

| Measurement | Pi 1.12.0 | pi-blood 0.1.1 | Change | Blood lower |
|:--|--:|--:|--:|--:|
| `--version`: elapsed (ms) | 254.16 [232.18–276.86] | 5.50 [5.23–6.70] | -97.8% | 20/20 |
| `--version`: CPU time (ms) | 246.17 [229.60–260.57] | 5.07 [4.85–5.64] | -97.9% | 20/20 |
| `-p` read: elapsed (ms) | 388.78 [345.63–439.46] | 13.04 [10.91–19.07] | -96.6% | 20/20 |
| `-p` read: CPU time (ms) | 369.94 [339.84–406.91] | 8.49 [7.96–9.38] | -97.7% | 20/20 |
| RPC: launch to state (ms) | 310.64 [283.92–345.07] | 6.57 [5.41–7.48] | -97.9% | 20/20 |
| RPC: warm state (µs) | 155.93 [105.46–185.18] | 57.95 [49.79–77.85] | -62.8% | 19/20 |
| RPC: prompt to settled (ms) | 64.90 [58.92–73.83] | 4.79 [4.49–7.16] | -92.6% | 20/20 |
| Fullscreen: first frame (ms) | 370.24 [335.67–417.24] | 6.63 [5.98–8.83] | -98.2% | 20/20 |
| Fullscreen: idle RSS (MiB) | 112.95 [112.46–113.92] | 10.76 [10.68–10.80] | -90.5% | 20/20 |
| Fullscreen: paced key (ms) | 2.33 [1.80–3.24] | 0.18 [0.17–0.24] | -92.1% | 20/20 |
| Fullscreen: back-to-back key (ms) | 1.00 [0.83–1.55] | 40.45 [40.42–40.49] | +3,951.1% | 0/20 |
| Fullscreen: Unicode paste (ms) | 18.47 [16.75–22.79] | 0.19 [0.16–0.23] | -99.0% | 20/20 |
| Fullscreen: resize (ms) | 4.04 [3.49–4.56] | 50.81 [38.74–60.54] | +1,157.1% | 0/20 |
| Fullscreen: Enter to reply (ms) | 101.02 [92.21–108.69] | 45.94 [45.14–49.18] | -54.5% | 20/20 |
| Fullscreen: post-reply RSS (MiB) | 120.85 [119.10–121.50] | 14.25 [14.18–14.38] | -88.2% | 20/20 |
| Fullscreen: terminal output (KiB) | 18.31 [18.31–18.31] | 10.29 [10.29–10.29] | -43.8% | 20/20 |
| Inline: first frame (ms) | 367.62 [333.99–412.53] | 5.96 [5.64–7.49] | -98.4% | 20/20 |
| Inline: idle RSS (MiB) | 113.03 [112.58–113.28] | 10.71 [10.60–10.86] | -90.5% | 20/20 |
| Inline: paced key (ms) | 1.98 [1.49–2.46] | 0.18 [0.15–0.23] | -90.7% | 20/20 |
| Inline: back-to-back key (ms) | 0.79 [0.66–0.90] | 40.46 [40.42–40.51] | +5,048.1% | 0/20 |
| Inline: Unicode paste (ms) | 19.41 [16.85–22.64] | 0.21 [0.16–0.63] | -98.9% | 20/20 |
| Inline: resize (ms) | 2.22 [2.04–2.86] | 51.03 [39.55–69.04] | +2,199.4% | 0/20 |
| Inline: Enter to reply (ms) | 97.52 [92.71–107.34] | 46.22 [45.00–48.88] | -52.6% | 20/20 |
| Inline: post-reply RSS (MiB) | 121.49 [120.73–121.78] | 14.21 [14.14–14.39] | -88.3% | 20/20 |
| Inline: terminal output (KiB) | 19.30 [19.30–19.30] | 11.17 [11.17–11.17] | -42.1% | 20/20 |

</details>

## Test conditions

- Intel Core i5-13400F, WSL2 Linux 6.6.87.2, x86-64, glibc 2.41, libcurl 8.14.1, Python 3.13.5 and `fdfind` 10.2.0. In the main run both programs could use CPUs 0–3. The driver and service used CPU 0. This was a shared machine, not an isolated lab host.
- [Upstream Pi](https://github.com/earendil-works/pi/tree/145f6b3a1f9239e82e587ad60a17290227ae1b55/packages/coding-agent): npm `@earendil-works/pi-coding-agent@1.12.0` on Node v22.24.0. [Native release](https://github.com/Lachine1/pi-blood/tree/v0.1.1): Blood 0.0.28, Clang 19, `--release`. A clean clone of the tag reproduced the 3,320,256-byte packaged executable, SHA-256 `a601df1be0c8eaa140329d1794ebac9147c48b0f1522a7423d2bdf4521ab0fb7`.
- Each profile ran 2 discarded warmup rounds, then 20 measured rounds of 5 workloads. The starting workload rotated. Each program went first in 10 of 20 pairs per workload. Across profiles: **200 measured pairs (400 processes), plus 40 warmup processes**. All checks passed. No measured samples were trimmed. The [report script](report.py) uses linear interpolation between ordered samples (`statistics.quantiles`, inclusive).

## What the timers measure

The [runner](run.py) invokes each CLI directly, one at a time. Each sample starts a new process with a fresh home and agent directory. The application gets the same temporary project, `read` as its only tool, dark theme, no session persistence and no extension or MCP discovery. Fixture setup and teardown are outside the timers. The OS page cache stays warm. Each profile starts with a private Node compile cache and reuses it for subsequent Pi processes; both runs verified that Node populated it.

- **Real work, local responses.** The prompt is `Read the note 猫 🧪`. A [loopback SSE fixture](../tests/render_compare.py#L54-L131) requests a read of `note.txt`. It checks the tool ID and exact UTF-8 contents, including the final newline, before returning the tool result as the answer. The file includes Markdown and a different marker per round. Both programs make two requests. No hosted inference, account, or provider latency enters the result. This is a comparison of the two applications on a shared path, not a language benchmark or a measure of model token speed. The [port implements a subset of Pi](../docs/COVERAGE.md).
- **Command line.** Wall time runs from just before process creation to Linux `pidfd` exit notification. Exit status and stdout must match. CPU time is the delta in child user + system time, not elapsed time; parallel threads can put it above wall time. `--version` does not call the provider. `-p` includes startup, the tool round trip, final output and exit.
- **RPC.** First state includes spawning, sending `get_state` and parsing its response. The warm measurement uses 32 more sequential calls in that process. The prompt runs from the request through `agent_settled`, not just the initial acknowledgement. The runner checks tool completion, non-aborted settlement and final text.
- **Terminal.** Both applications run in a real 96×28 Linux pseudo-terminal without tmux. The driver answers primary device-attributes queries. The initial frame must include the toolbar, model, context indicator and an exact-width rule. Timing stops when the driver reads the synchronized output terminator after the required new text. This measures bytes reaching the PTY, not pixels on a display. The separate [parity tests](../docs/COVERAGE.md#tests-that-exercise-both-implementations) compare screen cells.
- **Keys.** Each key must produce the expected accumulated draft and cursor before the next one is sent. For `Read`, the driver adds a 60 ms pause before each key, outside the timer. For ` the note`, it sends each next key immediately after the previous frame. This deliberately stresses redraw scheduling. It does not measure keyboard throughput or send nine keys in a single write. The final ` 猫 🧪` is one bracketed paste.
- **Resize and submit.** The driver sets the window to 72×21, 110×33, 62×20 and 96×28, sends `SIGWINCH` and waits for the new exact width and intact draft each time. Seeded pauses before each resize are the same for both programs. Enter-to-reply requires the tool path, the round marker and the final cache-hit footer. Ctrl+D must restore the terminal and exit successfully.
- **Memory and traffic.** RSS comes from the live main process’s `smaps_rollup`, 180 ms after the first frame and 120 ms after the reply frame. It includes shared pages, excludes other processes, and is neither heap size nor peak RSS. Output is the bytes read from the PTY up to the second snapshot, including control sequences but excluding teardown.

## How to reproduce it

Check out `main` for the runner. The [v0.1.1 tag](https://github.com/Lachine1/pi-blood/tree/v0.1.1) contains the application source as benchmarked, before this report was added. The runner uses Python 3.11+ on Linux, a PTY, `pidfd_open`, `/proc` and two available logical CPUs. Install `ripgrep`, `fd` (or Debian’s `fdfind`) and Node 22.24.0. The isolated child path is `/usr/bin:/bin` plus a temporary `fd` link. To build, use Blood 0.0.28, Clang 19 and the libcurl development headers, or pass `--binary` with the executable from [the release](https://github.com/Lachine1/pi-blood/releases/tag/v0.1.1).

From the repository root, first check the published numbers without building anything or calling the network:

```sh
python3 -B benchmarks/test_bench.py
for result in benchmarks/results/0.1.1-*.json; do
  python3 -B benchmarks/report.py "$result" --check-inputs --check benchmarks/README.md
done
```

To run both profiles, choose CPU IDs from `lscpu -e=CPU,CORE,SOCKET` and the process affinity mask. Here 0 and 2 were on different reported cores. Run the two profiles sequentially. The only network dependency in the following setup is installing the reference package.

```sh
set -eu
lab=$(mktemp -d)
npm install --prefix "$lab/ref" --no-save --no-audit --no-fund --ignore-scripts \
  @earendil-works/pi-coding-agent@1.12.0
ref="$lab/ref/node_modules/.bin/pi"
BLOOD_CC=clang-19 BLOOD_JOBS=2 bash scripts/build.sh --release
fd_bin=${PI_TEST_FD:-$(command -v fd || command -v fdfind)}
for cpu in all 2; do
  result="$lab/$cpu.json"
  python3 -B benchmarks/run.py --binary out/pi-blood --reference "$ref" \
    --fd "$fd_bin" --cpu "$cpu" --control-cpu 0 --warmups 2 --rounds 20 --out "$result"
  python3 -B benchmarks/report.py "$result" --check-inputs
done
```

`--rounds 2 --warmups 0` is enough for a smoke test. Use a new output path for each run. A failure leaves a `.partial` checkpoint, not a finished result. The report rejects missing or duplicated pairs, reordered trials, missing key events and invalid timings. Add `--json` to `report.py` for unrounded medians, quartiles, percentages and ratios.
