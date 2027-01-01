# pi-blood 0.1.4 performance

With 61 skills, the first frame reached a Linux PTY in **5.69 → 2.06 ms** and the full terminal palette settled in **5.92 → 2.51 ms**. These are medians for the previous and current releases on the default CPU profile. The tradeoff is 3.07 MiB more idle memory with a configured provider. All file reads used real files. No hosted inference was timed.

[Previous release comparison](#what-changed-from-013) · [Upstream comparison](#comparison-with-pi-1120) · [Idle cost](#idle-cost) · [Reproduce](#how-to-reproduce-it)

## How to read the tables

Each cell is **median [25th–75th percentile]** across 20 fresh processes. Each pair runs the same workload in both programs. The starting workload rotates and each program goes first 10 times. The two profiles use all four available logical CPUs with default workers, or CPU 2 with `BLOOD_JOBS`, `UV_THREADPOOL_SIZE` and `OMP_NUM_THREADS` set to 1. The harness and local server use CPU 0 in both profiles. The pinned profile changes worker limits as well as affinity.

The change column is `100 × (new median / baseline median − 1)`, computed before rounding. A negative number means lower time, memory or output. The final column counts pairs in which 0.1.4 was strictly lower. Repeated keys, resizes and state calls first reduce to the median within a process. The scorers use inclusive quartiles, keep every measured observation and exclude all warmups. Memory and byte counts are not timings. Each table comes from its own run, so the 0.1.4 numbers need not be identical between comparisons. There is no claim of statistical significance on this shared machine.

The test host was a shared Linux VM: 13th Gen Intel(R) Core(TM) i5-13400F, x86-64, glibc 2.41, libcurl 8.14.1, Python 3.13.5 and fdfind 10.2.0. [Upstream Pi](https://github.com/earendil-works/pi/tree/145f6b3a1f9239e82e587ad60a17290227ae1b55/packages/coding-agent) was npm `@earendil-works/pi-coding-agent@1.12.0` on Node v22.24.0. Both native binaries used Blood 0.0.28, Clang 19 and `--release`. The new executable is 3,418,552 bytes.

## What changed from 0.1.3

[Default samples](results/releases/0.1.4-default.json) · [Single-CPU samples](results/releases/0.1.4-single.json) · [Native comparison runner](revisions.py)

With 61 generated skills in the home directory, the median time to the first frame fell from **5.69 to 2.06 ms** on the default CPU mask. Including the terminal’s color replies, the median was **5.92 → 2.51 ms**. In a session with 1,000 messages, asking for the current state took **87.70 → 43.05 µs**. The entire tool turn in that session took **11.20 → 9.67 ms**.

A configured editor prepares the HTTP stack while it accepts input. That raised idle fullscreen RSS from 11.00 to 14.07 MiB before the first request. After the reply the difference was 0.11 MiB. Local-only commands and the offline fixture no longer load libcurl. The HTTP service in these measurements closes each connection. A separate [HTTP/1.1 test](../tests/transport_lifetime.py) verifies reuse on a server that permits it, not a claimed network speedup.

The new version had lower medians on **24 of 29 timings** in each profile. Both showed higher medians for the first RPC state, fullscreen Unicode paste and paced inline typing. A few other sub-millisecond input measurements changed direction between profiles. The quartiles overlap in many of those cases. The output byte medians did not change; all four RSS medians increased. Treat the small, noisy differences as inconclusive.

Each profile ran 20 measured rounds, with 8 pairs per round after 2 discarded rounds. Across both profiles: 320 measured pairs. The order alternated within each workload. The release comparison used the two Linux executables, with SHA-256 `2fbfa29151e51865209cf0833cd37829348927ea50ec0816a1da7f5fbd7c070c` (0.1.3) and `62a8dff75936ede5c6936046ca22af7fa76e0e993066259ef6a0d7e7d88de6d8` (0.1.4).

<details>
<summary>Four logical CPUs: all 35 release-to-release measurements</summary>

| Measurement | pi-blood 0.1.3 | pi-blood 0.1.4 | Change | Lower |
|:--|--:|--:|--:|--:|
| `--version`: elapsed (ms) | 4.52 [4.21–4.71] | 0.80 [0.72–0.90] | -82.3% | 20/20 |
| `--version`: CPU time (ms) | 4.38 [4.08–4.59] | 0.70 [0.64–0.79] | -84.0% | 20/20 |
| `-p` read: elapsed (ms) | 9.51 [8.58–9.70] | 8.73 [8.25–10.37] | -8.2% | 11/20 |
| `-p` read: CPU time (ms) | 7.67 [7.09–8.21] | 6.99 [6.78–9.01] | -8.8% | 11/20 |
| RPC: launch to state (ms) | 5.72 [5.15–6.23] | 5.88 [5.17–6.35] | +2.8% | 7/20 |
| RPC: warm state (µs) | 43.14 [42.39–43.90] | 42.31 [41.53–44.16] | -1.9% | 14/20 |
| RPC: prompt to settled (ms) | 3.34 [3.28–3.66] | 2.94 [2.86–3.03] | -11.9% | 19/20 |
| Fullscreen: first frame (ms) | 6.21 [5.55–6.99] | 1.70 [1.35–1.99] | -72.7% | 20/20 |
| Fullscreen: idle RSS (MiB) | 11.00 [10.94–11.05] | 14.07 [14.03–14.13] | +28.0% | 0/20 |
| Fullscreen: paced key (ms) | 0.89 [0.76–0.97] | 0.69 [0.52–0.90] | -22.9% | 16/20 |
| Fullscreen: back-to-back key (ms) | 0.49 [0.33–0.63] | 0.32 [0.23–0.52] | -34.1% | 14/20 |
| Fullscreen: Unicode paste (ms) | 0.63 [0.22–1.02] | 0.74 [0.51–1.08] | +16.4% | 8/20 |
| Fullscreen: resize (ms) | 1.04 [0.78–1.16] | 0.88 [0.66–1.03] | -15.5% | 11/20 |
| Fullscreen: Enter to reply (ms) | 8.72 [5.51–11.53] | 8.00 [4.11–11.01] | -8.3% | 13/20 |
| Fullscreen: post-reply RSS (MiB) | 14.52 [14.50–14.58] | 14.63 [14.56–14.67] | +0.8% | 7/20 |
| Fullscreen: terminal output (KiB) | 10.42 [10.42–10.42] | 10.42 [10.42–10.42] | +0.0% | 0/20 |
| Inline: first frame (ms) | 5.92 [5.47–7.23] | 1.85 [1.67–2.45] | -68.8% | 20/20 |
| Inline: idle RSS (MiB) | 10.99 [10.96–11.04] | 14.08 [14.03–14.14] | +28.1% | 0/20 |
| Inline: paced key (ms) | 0.70 [0.59–1.00] | 0.70 [0.44–0.86] | +0.8% | 13/20 |
| Inline: back-to-back key (ms) | 0.41 [0.25–0.57] | 0.30 [0.17–0.54] | -28.1% | 16/20 |
| Inline: Unicode paste (ms) | 0.78 [0.55–1.04] | 0.54 [0.40–0.95] | -30.1% | 13/20 |
| Inline: resize (ms) | 0.98 [0.83–1.14] | 0.95 [0.54–1.10] | -2.4% | 10/20 |
| Inline: Enter to reply (ms) | 10.69 [6.70–13.43] | 9.87 [7.61–11.73] | -7.7% | 11/20 |
| Inline: post-reply RSS (MiB) | 14.54 [14.47–14.61] | 14.64 [14.60–14.68] | +0.7% | 7/20 |
| Inline: terminal output (KiB) | 11.18 [11.18–11.18] | 11.18 [11.18–11.18] | +0.0% | 0/20 |
| Offline file read: elapsed (ms) | 5.74 [5.63–6.85] | 1.80 [1.69–3.11] | -68.7% | 20/20 |
| Offline file read: CPU time (ms) | 5.61 [5.41–6.62] | 1.80 [1.72–2.97] | -68.0% | 20/20 |
| 61 skills: first frame (ms) | 5.69 [5.54–5.82] | 2.06 [1.97–2.12] | -63.8% | 20/20 |
| 61 skills: launch through palette redraw (ms) | 5.92 [5.82–6.12] | 2.51 [2.36–3.29] | -57.6% | 18/20 |
| 61 skills: back-to-back key (ms) | 0.30 [0.17–0.45] | 0.34 [0.20–0.41] | +13.6% | 9/20 |
| 61 skills: Enter to reply (ms) | 10.58 [8.21–12.86] | 10.41 [7.82–13.36] | -1.6% | 9/20 |
| 1,000 messages: resume to state (ms) | 7.46 [7.39–7.65] | 7.63 [7.50–7.78] | +2.2% | 3/20 |
| 1,000 messages: warm state (µs) | 87.70 [86.55–88.87] | 43.05 [42.59–46.97] | -50.9% | 20/20 |
| 1,000 messages: prompt acknowledgement (ms) | 1.73 [1.70–1.79] | 0.79 [0.77–0.82] | -54.3% | 20/20 |
| 1,000 messages: prompt to settled (ms) | 11.20 [10.97–11.42] | 9.67 [9.15–10.05] | -13.6% | 18/20 |

</details>

<details>
<summary>One logical CPU: all 35 release-to-release measurements</summary>

| Measurement | pi-blood 0.1.3 | pi-blood 0.1.4 | Change | Lower |
|:--|--:|--:|--:|--:|
| `--version`: elapsed (ms) | 4.59 [4.29–5.09] | 0.87 [0.79–1.07] | -81.0% | 20/20 |
| `--version`: CPU time (ms) | 4.34 [4.09–4.61] | 0.65 [0.60–0.80] | -84.9% | 20/20 |
| `-p` read: elapsed (ms) | 8.93 [8.58–9.50] | 8.89 [8.40–9.07] | -0.5% | 10/20 |
| `-p` read: CPU time (ms) | 6.87 [6.30–7.24] | 6.77 [6.31–6.98] | -1.4% | 10/20 |
| RPC: launch to state (ms) | 5.65 [5.27–5.93] | 5.93 [5.33–6.70] | +5.0% | 7/20 |
| RPC: warm state (µs) | 43.44 [42.70–44.38] | 42.63 [42.16–43.96] | -1.9% | 14/20 |
| RPC: prompt to settled (ms) | 3.37 [3.27–3.47] | 2.91 [2.76–3.13] | -13.6% | 17/20 |
| Fullscreen: first frame (ms) | 5.51 [5.17–6.13] | 2.30 [1.91–2.69] | -58.3% | 20/20 |
| Fullscreen: idle RSS (MiB) | 11.00 [10.94–11.02] | 14.07 [14.01–14.13] | +27.9% | 0/20 |
| Fullscreen: paced key (ms) | 0.67 [0.57–0.88] | 0.73 [0.56–1.03] | +9.2% | 10/20 |
| Fullscreen: back-to-back key (ms) | 0.37 [0.17–0.55] | 0.38 [0.21–0.57] | +2.9% | 10/20 |
| Fullscreen: Unicode paste (ms) | 0.69 [0.54–0.84] | 0.81 [0.55–1.01] | +18.5% | 9/20 |
| Fullscreen: resize (ms) | 0.89 [0.60–1.14] | 0.75 [0.66–0.98] | -16.3% | 13/20 |
| Fullscreen: Enter to reply (ms) | 9.98 [7.47–11.54] | 8.51 [6.95–11.05] | -14.8% | 11/20 |
| Fullscreen: post-reply RSS (MiB) | 14.58 [14.50–14.61] | 14.61 [14.55–14.67] | +0.2% | 5/20 |
| Fullscreen: terminal output (KiB) | 10.42 [10.42–10.42] | 10.42 [10.42–10.42] | +0.0% | 0/20 |
| Inline: first frame (ms) | 5.99 [5.16–6.69] | 2.51 [1.82–2.86] | -58.1% | 20/20 |
| Inline: idle RSS (MiB) | 10.98 [10.92–11.02] | 14.07 [14.01–14.14] | +28.2% | 0/20 |
| Inline: paced key (ms) | 0.83 [0.62–0.91] | 0.87 [0.71–1.12] | +4.5% | 10/20 |
| Inline: back-to-back key (ms) | 0.42 [0.25–0.50] | 0.29 [0.11–0.45] | -30.3% | 13/20 |
| Inline: Unicode paste (ms) | 0.88 [0.49–1.11] | 0.58 [0.42–0.93] | -34.3% | 12/20 |
| Inline: resize (ms) | 0.98 [0.64–1.04] | 0.96 [0.77–1.08] | -1.3% | 10/20 |
| Inline: Enter to reply (ms) | 9.56 [5.68–11.22] | 8.84 [5.67–10.04] | -7.5% | 13/20 |
| Inline: post-reply RSS (MiB) | 14.54 [14.49–14.60] | 14.57 [14.54–14.65] | +0.2% | 8/20 |
| Inline: terminal output (KiB) | 11.18 [11.18–11.18] | 11.18 [11.18–11.18] | +0.0% | 0/20 |
| Offline file read: elapsed (ms) | 5.92 [5.58–6.88] | 1.76 [1.66–2.16] | -70.2% | 20/20 |
| Offline file read: CPU time (ms) | 5.30 [4.96–6.19] | 1.39 [1.31–1.70] | -73.7% | 20/20 |
| 61 skills: first frame (ms) | 5.81 [5.56–5.94] | 2.27 [2.09–2.40] | -60.8% | 20/20 |
| 61 skills: launch through palette redraw (ms) | 6.02 [5.80–6.15] | 4.66 [4.42–5.57] | -22.5% | 17/20 |
| 61 skills: back-to-back key (ms) | 0.40 [0.10–0.48] | 0.23 [0.14–0.40] | -42.5% | 12/20 |
| 61 skills: Enter to reply (ms) | 10.30 [6.97–11.53] | 9.48 [7.84–12.44] | -7.9% | 8/20 |
| 1,000 messages: resume to state (ms) | 7.58 [7.40–7.72] | 7.50 [7.48–7.68] | -1.1% | 9/20 |
| 1,000 messages: warm state (µs) | 88.91 [87.58–90.31] | 42.71 [41.98–43.74] | -52.0% | 20/20 |
| 1,000 messages: prompt acknowledgement (ms) | 1.76 [1.74–1.79] | 0.78 [0.76–0.81] | -55.6% | 20/20 |
| 1,000 messages: prompt to settled (ms) | 11.18 [10.93–11.54] | 9.66 [9.36–10.28] | -13.6% | 19/20 |

</details>

### Extra workloads for the two native versions

- **Offline read.** The built-in `portfixture/offline` model must read a different note each round and print its exact content. No HTTP library or provider is needed by the new build for this command.
- **Populated home.** A 188×49 fullscreen PTY starts with the default theme and 61 generated `SKILL.md` files. The driver verifies all names, responds to the foreground, background and 16 palette queries, and measures the completed redraw separately from first paint. It then types the prompt one character per frame, pastes the Unicode suffix, submits it, and requires the actual file marker and final usage footer.
- **Long session.** `--session` opens fresh copies of a deterministic Pi v3 log with 1,000 messages. The first state has to match the expected model, name and message count. Then come 32 warm state requests and a real tool turn. Both prompt timings start with the same request. Acknowledgement stops at `started`; completion requires `agent_settled`, a successful file read and the matching final answer.

## Comparison with Pi 1.12.0

[Default samples](results/0.1.4-default.json) · [Single-CPU samples](results/0.1.4-single.json) · [Upstream comparison runner](run.py)

In the two complete profiles, 0.1.4 recorded lower medians than Pi on all 19 timings, four RSS snapshots and two byte counts. Of 1,000 paired metric comparisons, 997 favored the native build. The other three were back-to-back key redraws. These measurements share processes: they came from 200 measured program pairs, not 1,000 independent launches. The idle windows are separate.

The [first default profile](rejected/0.1.4-default-zero-cpu.json) failed the existing positive CPU-time check. Linux accounted zero CPU time for two `--version` children, in rounds 0 and 14. The entire profile was rejected and repeated, including warmups. Neither the runner nor its thresholds changed. The [scorer tests](test_bench.py) require that file to fail validation. None of its samples are in either table.

<details>
<summary>Four logical CPUs: all 25 upstream comparisons</summary>

| Measurement | Pi 1.12.0 | pi-blood 0.1.4 | Change | Blood lower |
|:--|--:|--:|--:|--:|
| `--version`: elapsed (ms) | 165.14 [162.53–168.62] | 0.89 [0.84–1.41] | -99.5% | 20/20 |
| `--version`: CPU time (ms) | 204.12 [201.71–206.11] | 0.73 [0.71–1.23] | -99.6% | 20/20 |
| `-p` read: elapsed (ms) | 256.98 [253.07–259.30] | 8.90 [8.79–9.18] | -96.5% | 20/20 |
| `-p` read: CPU time (ms) | 325.46 [323.30–329.58] | 7.45 [7.31–7.98] | -97.7% | 20/20 |
| RPC: launch to state (ms) | 199.80 [198.40–202.94] | 5.35 [5.01–5.85] | -97.3% | 20/20 |
| RPC: warm state (µs) | 68.53 [66.92–74.48] | 42.51 [42.03–43.28] | -38.0% | 20/20 |
| RPC: prompt to settled (ms) | 52.86 [51.59–54.06] | 2.90 [2.81–3.04] | -94.5% | 20/20 |
| Fullscreen: first frame (ms) | 225.21 [221.57–227.19] | 1.70 [1.43–1.95] | -99.2% | 20/20 |
| Fullscreen: idle RSS (MiB) | 113.69 [112.92–113.96] | 14.06 [14.00–14.13] | -87.6% | 20/20 |
| Fullscreen: paced key (ms) | 5.22 [4.64–5.58] | 0.87 [0.57–1.01] | -83.3% | 20/20 |
| Fullscreen: back-to-back key (ms) | 1.06 [0.68–1.18] | 0.38 [0.16–0.50] | -64.3% | 20/20 |
| Fullscreen: Unicode paste (ms) | 18.90 [17.81–21.48] | 0.81 [0.48–1.16] | -95.7% | 20/20 |
| Fullscreen: resize (ms) | 5.02 [4.28–5.33] | 0.72 [0.58–0.80] | -85.6% | 20/20 |
| Fullscreen: Enter to reply (ms) | 79.46 [77.94–80.50] | 7.61 [5.81–10.91] | -90.4% | 20/20 |
| Fullscreen: post-reply RSS (MiB) | 121.38 [120.60–121.70] | 14.61 [14.52–14.70] | -88.0% | 20/20 |
| Fullscreen: terminal output (KiB) | 18.18 [18.18–18.31] | 10.43 [10.43–10.43] | -42.6% | 20/20 |
| Inline: first frame (ms) | 224.62 [222.41–227.55] | 1.72 [1.54–1.93] | -99.2% | 20/20 |
| Inline: idle RSS (MiB) | 113.19 [112.86–113.64] | 14.08 [14.00–14.13] | -87.6% | 20/20 |
| Inline: paced key (ms) | 3.94 [3.27–5.04] | 0.61 [0.51–0.74] | -84.5% | 20/20 |
| Inline: back-to-back key (ms) | 0.64 [0.54–0.82] | 0.28 [0.11–0.50] | -55.2% | 18/20 |
| Inline: Unicode paste (ms) | 18.42 [16.60–20.62] | 0.76 [0.61–1.05] | -95.9% | 20/20 |
| Inline: resize (ms) | 4.26 [3.51–4.98] | 0.87 [0.59–1.07] | -79.5% | 20/20 |
| Inline: Enter to reply (ms) | 79.54 [77.21–82.03] | 8.55 [7.65–9.95] | -89.3% | 20/20 |
| Inline: post-reply RSS (MiB) | 121.04 [120.54–121.41] | 14.63 [14.59–14.68] | -87.9% | 20/20 |
| Inline: terminal output (KiB) | 18.23 [18.23–19.30] | 11.19 [11.19–11.19] | -38.6% | 20/20 |

</details>

<details>
<summary>One logical CPU: all 25 upstream comparisons</summary>

| Measurement | Pi 1.12.0 | pi-blood 0.1.4 | Change | Blood lower |
|:--|--:|--:|--:|--:|
| `--version`: elapsed (ms) | 195.32 [191.56–197.35] | 0.93 [0.87–1.30] | -99.5% | 20/20 |
| `--version`: CPU time (ms) | 191.25 [187.50–193.25] | 0.66 [0.64–1.00] | -99.7% | 20/20 |
| `-p` read: elapsed (ms) | 289.15 [285.62–292.98] | 8.64 [8.45–9.16] | -97.0% | 20/20 |
| `-p` read: CPU time (ms) | 283.62 [280.75–287.97] | 6.38 [6.26–6.81] | -97.7% | 20/20 |
| RPC: launch to state (ms) | 235.87 [233.80–238.27] | 5.24 [5.04–5.56] | -97.8% | 20/20 |
| RPC: warm state (µs) | 76.49 [69.04–87.39] | 42.24 [41.48–43.80] | -44.8% | 20/20 |
| RPC: prompt to settled (ms) | 49.26 [48.83–50.44] | 2.91 [2.83–3.04] | -94.1% | 20/20 |
| Fullscreen: first frame (ms) | 276.32 [273.75–279.68] | 2.25 [1.88–2.48] | -99.2% | 20/20 |
| Fullscreen: idle RSS (MiB) | 113.26 [112.86–113.48] | 14.04 [14.01–14.12] | -87.6% | 20/20 |
| Fullscreen: paced key (ms) | 5.37 [3.65–5.77] | 0.65 [0.56–0.83] | -87.9% | 20/20 |
| Fullscreen: back-to-back key (ms) | 1.04 [0.86–1.16] | 0.41 [0.15–0.53] | -60.2% | 19/20 |
| Fullscreen: Unicode paste (ms) | 18.01 [17.08–18.92] | 0.71 [0.34–0.95] | -96.0% | 20/20 |
| Fullscreen: resize (ms) | 6.27 [5.82–6.95] | 0.69 [0.57–0.92] | -88.9% | 20/20 |
| Fullscreen: Enter to reply (ms) | 82.66 [81.67–84.31] | 8.10 [6.11–9.67] | -90.2% | 20/20 |
| Fullscreen: post-reply RSS (MiB) | 121.98 [121.58–122.13] | 14.57 [14.54–14.61] | -88.1% | 20/20 |
| Fullscreen: terminal output (KiB) | 18.31 [18.31–18.31] | 10.43 [10.43–10.43] | -43.0% | 20/20 |
| Inline: first frame (ms) | 275.12 [273.21–278.04] | 1.90 [1.63–2.26] | -99.3% | 20/20 |
| Inline: idle RSS (MiB) | 113.15 [112.96–113.36] | 14.11 [14.04–14.15] | -87.5% | 20/20 |
| Inline: paced key (ms) | 4.47 [3.74–5.04] | 0.87 [0.81–0.93] | -80.6% | 20/20 |
| Inline: back-to-back key (ms) | 0.72 [0.62–1.12] | 0.26 [0.18–0.39] | -63.9% | 20/20 |
| Inline: Unicode paste (ms) | 19.00 [17.66–20.15] | 0.81 [0.46–1.15] | -95.7% | 20/20 |
| Inline: resize (ms) | 4.52 [3.61–5.18] | 0.75 [0.68–1.01] | -83.4% | 20/20 |
| Inline: Enter to reply (ms) | 80.19 [78.87–82.74] | 7.95 [4.77–11.78] | -90.1% | 20/20 |
| Inline: post-reply RSS (MiB) | 121.92 [121.79–122.07] | 14.61 [14.55–14.67] | -88.0% | 20/20 |
| Inline: terminal output (KiB) | 19.30 [19.30–19.30] | 11.19 [11.19–11.19] | -42.0% | 20/20 |

</details>

## Idle cost

Across 12 idle windows totaling 48.17 seconds, 0.1.4 recorded no process CPU ticks, voluntary main-thread context switches or PTY output. A tick here is 10 ms. Zero recorded ticks cannot rule out work below that resolution.

Each cell is **median CPU as a percentage of one logical CPU / median voluntary main-thread switches per second**. The [runner](measure_idle.py) rotated the order of all three programs. It allowed 1.2 seconds to settle before each four-second window, at startup and again after a verified file read. The programs ran on CPU 2 with the driver on CPU 0. Each had to respond to another key and restore the terminal. [Raw idle measurements](results/idle/0.1.4.json)

| Mode and checkpoint | 0.1.3 | 0.1.4 | Pi 1.12.0 |
|:--|--:|--:|--:|
| Fullscreen, after launch | 0.00% / 0.00 | 0.00% / 0.00 | 0.00% / 0.25 |
| Fullscreen, after a read | 0.00% / 0.00 | 0.00% / 0.00 | 1.74% / 0.75 |
| Inline, after launch | 0.00% / 0.00 | 0.00% / 0.00 | 0.00% / 0.25 |
| Inline, after a read | 0.00% / 0.00 | 0.00% / 0.00 | 1.75% / 1.49 |

## The five shared workloads

The [runner](run.py) invokes each CLI directly, one at a time. Each sample starts a new process with a fresh home and agent directory. In the shared workloads, the application gets the same temporary project, `read` as its only tool, dark theme, no session persistence and no extension or MCP discovery. Fixture setup and teardown are outside the timers. The OS page cache stays warm. Each profile starts with a private Node compile cache and reuses it for subsequent Pi processes; both runs verified that Node populated it.

- **Real work, local responses.** The prompt is `Read the note 猫 🧪`. A [loopback SSE fixture](../tests/render_compare.py#L54-L131) requests a read of `note.txt`. It checks the tool ID and exact UTF-8 contents, including the final newline, before returning the tool result as the answer. The file includes Markdown and a different marker per round. Both programs make two requests. No hosted inference, account, or provider latency enters the result. This is a comparison of the two applications on a shared path, not a language benchmark or a measure of model token speed. The [port implements a subset of Pi](../docs/COVERAGE.md).
- **Command line.** Wall time runs from just before process creation to Linux `pidfd` exit notification. Exit status and stdout must match. CPU time is the delta in child user + system time, not elapsed time; parallel threads can put it above wall time. `--version` does not call the provider. `-p` includes startup, the tool round trip, final output and exit.
- **RPC.** First state includes spawning, sending `get_state` and parsing its response. The warm measurement uses 32 more sequential calls in that process. The prompt runs from the request through `agent_settled`, not just the initial acknowledgement. The runner checks tool completion, non-aborted settlement and final text.
- **Terminal.** Both applications run in a real 96×28 Linux pseudo-terminal without tmux. The driver answers primary device-attributes queries. The initial frame must include the toolbar, model, context indicator and an exact-width rule. Timing stops when the driver reads the synchronized output terminator after the required new text. This measures bytes reaching the PTY, not pixels on a display. The separate [parity tests](../docs/COVERAGE.md#tests-that-exercise-both-implementations) compare screen cells.
- **Keys.** Each key must produce the expected accumulated draft and cursor before the next one is sent. For `Read`, the driver adds a 60 ms pause before each key, outside the timer. For ` the note`, it sends each next key immediately after the previous frame. This deliberately stresses redraw scheduling. It does not measure keyboard throughput or send nine keys in a single write. The final ` 猫 🧪` is one bracketed paste.
- **Resize and submit.** The driver sets the window to 72×21, 110×33, 62×20 and 96×28, sends `SIGWINCH` and waits for the new exact width and intact draft each time. Seeded pauses before each resize are the same for both programs. Enter-to-reply requires the tool path, the round marker and the final cache-hit footer. Ctrl+D must restore the terminal and exit successfully.
- **Memory and traffic.** RSS comes from the live main process’s `smaps_rollup`, 180 ms after the first frame and 120 ms after the reply frame. It includes shared pages, excludes other processes, and is neither heap size nor peak RSS. Output is the bytes read from the PTY up to the second snapshot, including control sequences but excluding teardown.

## How to reproduce it

From the root of this checkout, `python3 -B benchmarks/test_bench.py` validates the archived samples and includes negative controls for missing records, stale frames, bad timestamps and mismatched inputs. No provider or npm install is needed to check the saved data.

To time a new run, use Linux with Python 3.11+, a PTY, `pidfd_open`, `/proc`, `fd` (or `fdfind`), `rg` and at least two available CPUs. Use the released [0.1.3 binary](https://github.com/Lachine1/pi-blood/releases/tag/v0.1.3) as the earlier version, and build the current source using `BLOOD_CC=clang-19 BLOOD_JOBS=2 bash scripts/build.sh --release`. Use `--previous` to name the old executable and `--current` for the new one. The optional upstream comparison needs the Pi 1.12.0 CLI from an isolated installation, plus Node in `/usr/bin` or `/bin`.

Set `old`, `fd_bin` and `ref` to absolute paths for those three executables. Choose the control and application CPUs from `lscpu -e=CPU,CORE,SOCKET` and the allowed affinity mask. For each runner, use `--cpu all` and then `--cpu 2` with a new output name. Run one at a time. A failed execution leaves a `.partial` checkpoint. The timing scorers also check the complete trial order, input digests and sample counts.

```sh
python3 -B benchmarks/revisions.py --previous "$old" --current out/pi-blood --fd "$fd_bin" --cpu all --control-cpu 0 --warmups 2 --rounds 20 --out native.json
python3 -B benchmarks/revisions.py --report native.json
python3 -B benchmarks/run.py --binary out/pi-blood --reference "$ref" --fd "$fd_bin" --cpu all --control-cpu 0 --warmups 2 --rounds 20 --out upstream.json
python3 -B benchmarks/report.py upstream.json --check-inputs
python3 -B benchmarks/measure_idle.py --binary out/pi-blood --before "$old" --reference "$ref" --cpu 2 --control-cpu 0 --fd "$fd_bin" --seconds 4 --out idle.json
```

Add `--json` to either timing report for unrounded medians and quartiles, or `--check benchmarks/README.md` to compare a saved sample set to these tables. The upstream runner still differs from the [0.1.2 report](https://github.com/Lachine1/pi-blood/tree/v0.1.2/benchmarks) only in the version pin. `report.py` reconstructs that one line to verify older runner hashes. Earlier raw measurements remain in `results/`.
