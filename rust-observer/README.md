# Optional Rust UPnP observer

The bridge still runs in Python. A local PyO3 extension can decode a changed track's UPnP fields, artist roles, movement annotations, catalog identity and media fingerprint. The extension runs inside the bridge process. It opens no sockets and creates no worker or timer.

Both engines share the existing bounded SOAP and DIDL XML parsers, duration rules, text limits, local artwork policy and display logic. A bridge keeps one in-memory snapshot keyed by exact metadata, track URI and duration. A hit skips DIDL decoding. Position and local artwork lookups stay live. A non-playing state clears the snapshot. Library browsing and the other playback sources stay in Python.

## Build and compare

Use a recent stable Rust toolchain and activate the bridge's Python virtual environment. From the repository root run

```sh
python -m pip install 'maturin>=1.9,<2'
cd rust-observer
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
maturin build --locked --release -i python
python -m pip install --force-reinstall target/wheels/frame_observer-*.whl
cd ..
python -m unittest test_upnp_observer test_convostreamer
python benchmark_upnp.py
```

Build one matching wheel per operating system and architecture. Use a clean wheel directory. Only install the wheel on the listening host if you built it elsewhere for that platform. Keep the rest of the bridge at the same revision, including `upnp_observer.py`.

Set `"upnp_observer": "rust"` in the private UPnP config and restart the bridge. Check for `Using Rust UPnP observer` at startup. A missing or incompatible extension emits a warning and selects Python. Remove the setting or use `"python"` and restart to revert. The offline benchmark refuses to compare two Python instances.

## Offline replay

Two synthetic SOAP responses per playing poll include changing elapsed time. The harness alternates engine order and reports medians across five rounds of 2,000 polls after warmup. The no-reuse control clears the snapshot before each poll. The first three cases include five credits. The last changes tracks every poll and stresses deduplication.

One macOS arm64 run with CPython 3.14.1 and a Rust 1.100.1 release build, microseconds per poll

| Workload | Python CPU | Rust CPU | Python p95 wall | Rust p95 wall |
| --- | ---: | ---: | ---: | ---: |
| Same track, reuse disabled | 61.14 | 61.14 | 65.33 | 63.79 |
| Same track, reuse enabled | 34.57 | 34.13 | 37.71 | 37.21 |
| Track change | 61.84 | 60.64 | 68.16 | 64.58 |
| Track change with 100 credits | 538.66 | 333.80 | 578.98 | 362.90 |

Reuse saved more CPU than switching engines in ordinary playback. Rust's clearest advantage here was the large credit list. Small timing differences vary between runs. The harness includes SOAP parsing and metadata handling. It excludes network I/O, catalog queries, rendering and TV transfers. These figures cannot establish a change in power draw, electrical noise or sound quality.
