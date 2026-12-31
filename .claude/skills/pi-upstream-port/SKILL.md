---
name: pi-upstream-port
description: Use when porting another Pi behavior into native Blood.
---

1. Match the pinned commit in `UPSTREAM` and locate the source and corresponding tests via `PORT-MAP.csv`. Read the behavior, not just the public type.
2. Extend a named regression case. Exercise the version before the patch to show the case fails at the right boundary. Keep live inference and user settings out of it. Place a test-only provider under `tests/oracle` when the question requires the official Pi executable.
3. Decide the observable contract: raw JSONL framing, ordered events, final text, argv, file bytes, editor cells or parent links. For sessions, test both directions on copies. For streaming tools, split a frame, cancel during a callback and include malformed and incomplete batches. Distinguish a recorded call from a runnable one.
4. Test the affected package and recheck the owning app. For concurrent work, stage each worker's dependency closure in a private directory; a Blood test selector does not prevent unfinished siblings from being discovered. Only the parent integrates shared manifests and runs the release build.
5. Update evidence and explicit gaps. Run `PI_TEST_FD=/path/to/fd bash scripts/check.sh --build --reference /absolute/path/to/pi` with the isolated Pi 1.12.0 installation. Ship the verified ELF and adjacent optional extension host, not the Node oracle.
6. For terminal work, keep the unpaired `tests/terminal_compare.py` diagnostic. Do not hardcode missing extensions, warnings or usage. Use `python3 -B tests/render_compare.py out/pi-blood --reference /absolute/path/to/pi --fd /path/to/fd --diff` for identical-input comparisons, including raw styled rows, cursor visibility, cursor position and all scrollback. Both sides must read and return the same real file. Fail a negative control before trusting a new check.
7. Check resize over existing shell output separately from a new pane. Run `tests/terminal_scroll.py` and, when GTK/VTE is available, `tests/vte_reflow.py` under private Xvfb. Erasing from the top of a pane can push a duplicate frame into history; a scrolled direct VTE can reflow erased blank lines differently from tmux. Assert one draft, reply, header and footer, not just the presence of a result.
