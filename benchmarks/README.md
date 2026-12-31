# Pi 1.12.0 vs. pi-blood 0.1.2

The new terminal waits for input instead of waking every millisecond. Across 12 idle windows totaling 48.18 seconds, Linux recorded **zero process CPU ticks and zero voluntary context switches on the main thread** for pi-blood 0.1.2. Its median fullscreen key redraw immediately after a frame was 0.50 ms, compared with 0.93 ms in upstream Pi.

[Idle data](results/idle/0.1.2.json) · [Default samples](results/0.1.2-default.json) · [Single-CPU samples](results/0.1.2-single.json) · [Run it yourself](#how-to-reproduce-it)

## What happened to the idle polling loop?

The [intermediate build](https://github.com/Lachine1/pi-blood/commit/719a0a2d746ab2044b253bc1e4bf6f9fe82aea8a) shortened the earlier input poll to 1 ms to speed up redraws. Its main thread voluntarily switched out a median of 860 times a second even when the terminal was quiet. The [new event loop](../pkg/pi/wait.blood) waits for stdin, the window-change pipe or the process signal descriptor. A lone Escape and a missing cursor reply still have timeouts. If the platform cannot supply the watch descriptors, it uses a bounded fallback.

Cells show **CPU as a percentage of one logical CPU / voluntary main-thread context switches per second**. Each value is the median of three four-second windows. One CPU tick here is 10 ms, about 0.25% of a four-second window. A reading of 0.00% means no ticks were recorded, not proof that the program never used the CPU.

| Idle period | Polling build `719a0a2` | pi-blood 0.1.2 | Pi 1.12.0 |
|:--|--:|--:|--:|
| Fullscreen, after launch | 4.48% / 862.42 | 0.00% / 0.00 | 0.00% / 0.25 |
| Fullscreen, after a read | 4.73% / 861.74 | 0.00% / 0.00 | 1.74% / 0.75 |
| Inline, after launch | 4.48% / 862.08 | 0.00% / 0.00 | 0.00% / 0.25 |
| Inline, after a read | 4.98% / 858.02 | 0.00% / 0.00 | 1.49% / 1.74 |

The [idle runner](measure_idle.py) rotated the order of all three programs. Each started in an isolated PTY on CPU 2, with the driver on CPU 0. It let the UI settle for 1.2 seconds before each window, first at startup and then after a real local file read. It used `/proc/PID/stat` for process CPU ticks and `/proc/PID/status` for the main thread’s voluntary switches. Each process had to echo fresh input, clear the draft and restore the terminal on exit. The single short observation that motivated this change and these repeated measurements took place at different times on a shared VM.

## The original 25 measurements

Blood recorded lower medians for all 19 timings, 4 memory snapshots and 2 terminal byte counts on both CPU profiles. It scored lower on 996 of 1,000 individual metric comparisons. The 4 exceptions were back-to-back keystrokes. These comparisons share processes, so they are not 1,000 independent launches. Idle CPU is a separate test, not an extra timing win.

### Four logical CPUs, default workers

Each cell shows the **median [25th–75th percentile]** across 20 fresh processes. Repeated events within a process first reduce to one median for that process. Change is `100 × (Blood median / Pi median − 1)` before rounding. Negative means less time, memory or output. The last column counts pairs where Blood was strictly lower. The byte counts are not speed measurements.

| Measurement | Pi 1.12.0 | pi-blood 0.1.2 | Change | Blood lower |
|:--|--:|--:|--:|--:|
| `--version`: elapsed (ms) | 165.10 [163.14–166.69] | 4.87 [4.33–6.82] | -97.1% | 20/20 |
| `--version`: CPU time (ms) | 202.83 [201.74–205.71] | 4.75 [4.21–6.63] | -97.7% | 20/20 |
| `-p` read: elapsed (ms) | 257.67 [255.56–259.63] | 8.62 [8.15–9.39] | -96.7% | 20/20 |
| `-p` read: CPU time (ms) | 324.97 [322.88–328.57] | 7.04 [6.89–7.99] | -97.8% | 20/20 |
| RPC: launch to state (ms) | 201.47 [199.11–203.84] | 5.10 [4.74–6.03] | -97.5% | 20/20 |
| RPC: warm state (µs) | 68.87 [66.71–71.26] | 44.32 [43.93–44.97] | -35.6% | 20/20 |
| RPC: prompt to settled (ms) | 53.51 [52.61–55.52] | 3.42 [3.32–3.49] | -93.6% | 20/20 |
| Fullscreen: first frame (ms) | 225.69 [224.11–227.24] | 6.57 [5.74–7.04] | -97.1% | 20/20 |
| Fullscreen: idle RSS (MiB) | 113.51 [113.16–113.87] | 10.93 [10.86–10.95] | -90.4% | 20/20 |
| Fullscreen: paced key (ms) | 4.73 [3.34–5.78] | 0.76 [0.56–0.89] | -83.9% | 20/20 |
| Fullscreen: back-to-back key (ms) | 0.93 [0.80–1.17] | 0.50 [0.43–0.57] | -46.7% | 19/20 |
| Fullscreen: Unicode paste (ms) | 18.09 [17.43–19.15] | 0.82 [0.33–1.01] | -95.5% | 20/20 |
| Fullscreen: resize (ms) | 5.70 [4.95–6.17] | 0.94 [0.72–1.07] | -83.5% | 20/20 |
| Fullscreen: Enter to reply (ms) | 77.79 [76.63–79.32] | 9.59 [6.09–11.87] | -87.7% | 20/20 |
| Fullscreen: post-reply RSS (MiB) | 121.39 [121.16–121.64] | 14.49 [14.45–14.55] | -88.1% | 20/20 |
| Fullscreen: terminal output (KiB) | 18.18 [18.18–18.22] | 10.29 [10.29–10.29] | -43.4% | 20/20 |
| Inline: first frame (ms) | 226.65 [224.90–227.89] | 6.00 [5.28–6.69] | -97.4% | 20/20 |
| Inline: idle RSS (MiB) | 113.31 [112.71–113.92] | 10.95 [10.90–11.01] | -90.3% | 20/20 |
| Inline: paced key (ms) | 4.63 [3.47–5.22] | 0.82 [0.76–1.03] | -82.3% | 20/20 |
| Inline: back-to-back key (ms) | 0.87 [0.62–1.18] | 0.38 [0.31–0.48] | -56.5% | 19/20 |
| Inline: Unicode paste (ms) | 18.48 [16.72–20.18] | 0.41 [0.24–0.90] | -97.8% | 20/20 |
| Inline: resize (ms) | 4.50 [3.85–5.08] | 0.72 [0.58–1.01] | -83.9% | 20/20 |
| Inline: Enter to reply (ms) | 79.08 [77.58–80.80] | 11.83 [8.08–13.04] | -85.0% | 20/20 |
| Inline: post-reply RSS (MiB) | 121.38 [120.62–121.76] | 14.49 [14.46–14.54] | -88.1% | 20/20 |
| Inline: terminal output (KiB) | 18.23 [18.23–19.30] | 11.17 [11.17–11.17] | -38.7% | 20/20 |

### Single CPU

Both programs ran on logical CPU 2, with `UV_THREADPOOL_SIZE`, `OMP_NUM_THREADS` and `BLOOD_JOBS` set to `1`. The driver and local service used CPU 0. This changes affinity and worker settings together.

<details>
<summary>All single-CPU results</summary>

| Measurement | Pi 1.12.0 | pi-blood 0.1.2 | Change | Blood lower |
|:--|--:|--:|--:|--:|
| `--version`: elapsed (ms) | 194.61 [192.23–196.33] | 4.61 [4.34–5.75] | -97.6% | 20/20 |
| `--version`: CPU time (ms) | 190.41 [187.85–192.08] | 4.33 [4.07–5.35] | -97.7% | 20/20 |
| `-p` read: elapsed (ms) | 291.01 [286.42–294.53] | 8.86 [8.73–9.08] | -97.0% | 20/20 |
| `-p` read: CPU time (ms) | 284.69 [281.16–288.84] | 6.65 [6.30–6.89] | -97.7% | 20/20 |
| RPC: launch to state (ms) | 233.41 [231.78–236.99] | 5.28 [4.92–5.64] | -97.7% | 20/20 |
| RPC: warm state (µs) | 74.88 [67.90–82.55] | 43.66 [42.74–44.05] | -41.7% | 20/20 |
| RPC: prompt to settled (ms) | 50.00 [49.18–50.70] | 3.44 [3.34–3.51] | -93.1% | 20/20 |
| Fullscreen: first frame (ms) | 277.23 [273.81–281.71] | 5.53 [4.98–6.04] | -98.0% | 20/20 |
| Fullscreen: idle RSS (MiB) | 113.73 [113.08–113.97] | 10.96 [10.93–11.01] | -90.4% | 20/20 |
| Fullscreen: paced key (ms) | 4.47 [3.28–5.49] | 0.80 [0.55–1.02] | -82.1% | 20/20 |
| Fullscreen: back-to-back key (ms) | 1.09 [0.96–1.20] | 0.31 [0.14–0.41] | -71.4% | 20/20 |
| Fullscreen: Unicode paste (ms) | 18.28 [17.67–20.11] | 0.59 [0.43–0.79] | -96.8% | 20/20 |
| Fullscreen: resize (ms) | 5.49 [4.95–6.82] | 0.66 [0.62–0.76] | -88.0% | 20/20 |
| Fullscreen: Enter to reply (ms) | 83.39 [80.62–85.04] | 9.34 [6.04–11.72] | -88.8% | 20/20 |
| Fullscreen: post-reply RSS (MiB) | 122.39 [121.62–122.54] | 14.52 [14.45–14.57] | -88.1% | 20/20 |
| Fullscreen: terminal output (KiB) | 18.31 [18.31–18.31] | 10.29 [10.29–10.29] | -43.8% | 20/20 |
| Inline: first frame (ms) | 277.28 [274.12–278.81] | 5.97 [5.32–6.38] | -97.8% | 20/20 |
| Inline: idle RSS (MiB) | 113.55 [113.08–113.78] | 10.93 [10.90–11.02] | -90.4% | 20/20 |
| Inline: paced key (ms) | 4.78 [2.87–5.77] | 0.76 [0.54–0.94] | -84.1% | 20/20 |
| Inline: back-to-back key (ms) | 0.90 [0.73–1.05] | 0.37 [0.15–0.46] | -59.5% | 18/20 |
| Inline: Unicode paste (ms) | 19.22 [14.84–21.18] | 0.68 [0.55–0.99] | -96.5% | 20/20 |
| Inline: resize (ms) | 4.51 [3.94–5.19] | 0.80 [0.61–0.92] | -82.3% | 20/20 |
| Inline: Enter to reply (ms) | 82.56 [79.58–85.03] | 10.78 [9.13–11.82] | -86.9% | 20/20 |
| Inline: post-reply RSS (MiB) | 122.29 [121.97–122.47] | 14.51 [14.44–14.53] | -88.1% | 20/20 |
| Inline: terminal output (KiB) | 19.30 [19.30–19.30] | 11.17 [11.17–11.17] | -42.1% | 20/20 |

</details>

## Test conditions

- Intel Core i5-13400F, Linux 6.6.87.2, x86-64, glibc 2.41, libcurl 8.14.1, Python 3.13.5 and `fdfind` 10.2.0. In the main run both programs could use CPUs 0–3. The driver and service used CPU 0. This was a shared machine, not an isolated lab host.
- [Upstream Pi](https://github.com/earendil-works/pi/tree/145f6b3a1f9239e82e587ad60a17290227ae1b55/packages/coding-agent): npm `@earendil-works/pi-coding-agent@1.12.0` on Node v22.24.0. [Native release](https://github.com/Lachine1/pi-blood/tree/v0.1.2): Blood 0.0.28, Clang 19, `--release`. The 3,381,696-byte executable has SHA-256 `9d3dd617dada99e1a7f159feafae6e384d94910a2b03838833421bbd500199cf`.
- Each profile ran 2 discarded warmup rounds, then 20 measured rounds of 5 workloads. The starting workload rotated. Each program went first in 10 of 20 pairs per workload. Across profiles: **200 measured pairs (400 processes), plus 40 warmup processes**. All checks passed. No measured samples were trimmed. The [report script](report.py) uses linear interpolation between ordered samples (`statistics.quantiles`, inclusive).

The only change in [run.py](run.py) since the [0.1.1 report](https://github.com/Lachine1/pi-blood/blob/65f7b86e9ce6c616172fd9f408e98958b751cc4c/benchmarks/README.md) is the expected version string. The old raw samples are still in `results/`. For `--check-inputs` the scorer reconstructs that line to verify the earlier runner hash; the workload, checks and aggregation did not change.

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

Use the [v0.1.2 tag](https://github.com/Lachine1/pi-blood/tree/v0.1.2) for both the code and the benchmark scripts. The runner uses Python 3.11+ on Linux, a PTY, `pidfd_open`, `/proc` and two available logical CPUs. Install `ripgrep`, `fd` (or Debian’s `fdfind`) and Node 22.24.0. The isolated child path is `/usr/bin:/bin` plus a temporary `fd` link. To build, use Blood 0.0.28, Clang 19 and the libcurl development headers, or pass `--binary` with the executable from [the release](https://github.com/Lachine1/pi-blood/releases/tag/v0.1.2).

From the repository root, first check the published numbers without building anything or calling the network:

```sh
python3 -B benchmarks/test_bench.py
for result in benchmarks/results/0.1.2-*.json; do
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

### Rerun the idle comparison

Use the same `lab`, `ref` and `fd_bin` values as above. The command below builds the intermediate polling version outside the checkout. Omit `--before` to compare just upstream Pi and the current build. The polling revision still prints `0.1.1`; it is not the v0.1.1 release. The raw idle samples record its separate binary hash.

```sh
mkdir "$lab/before"
git archive 719a0a2 | tar -x -C "$lab/before"
(cd "$lab/before" && BLOOD_CC=clang-19 BLOOD_JOBS=2 bash scripts/build.sh --release)
python3 -B benchmarks/measure_idle.py --binary out/pi-blood --reference "$ref" \
  --before "$lab/before/out/pi-blood" --fd "$fd_bin" --cpu 2 --control-cpu 0 \
  --seconds 4 --out "$lab/idle.json"
```
