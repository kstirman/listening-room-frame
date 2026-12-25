# Changelog

## 2026-12-25

Keep [local recording IDs](RECORDING-IDS.md) across retags and moves using audio checksums. Preserve separate copies when the audio is identical.

Assign [private recording IDs](RECORDING-IDS.md) to existing catalog entries and future imports. Resolve direct playback and player proxies against the same reviewed recording when their source evidence agrees.

Refresh local file size and modification time after a successful library rescan even when the tags are unchanged. Direct paths and unique player metadata matches then resolve to the same reviewed record.

Restore movement position and whole-work duration when a player adds the work name to a movement title. Verified editions can match the complete combined title and exact duration while retaining checks for ambiguous tracks and conflicting saved IDs.

## 2026-12-24

Recognize [Audirvāna processing links](SIGNAL.md#audirvāna-through-dspbridge) and optionally match them to a unique, current local recording for artwork and listening statistics. Add a Qobuz or Local Server label when the current renderer metadata supports it. Accept a shortened Studio artist credit only for a unique verified recording. Unknown-provider links still block paid generation.

Add the opt-in idle photo story mix with linked sequences, matched pairs,
small editorial spreads, calendar comparisons and confirmed-history mosaics.
Prepare complete groups in the bounded photo queue. Recheck album membership
and exclusions before TV selection and resume from the last confirmed screen.

## 2026-12-23

Fill the full screen without borders or gutters. Keep large featured collages dense when several editions share artwork. Retain the existing history limit.

Add optional paired classical composer headings for background eligibility and refresh remembered music cards after a layout upgrade.

Unify plain and illustrated UPnP cards, adapt text shading to the saved landscape and enlarge signal details. Highlight the current movement or part within the whole work. Feature the active sleeve in large display collages and compare cover art locally to reduce repeats. Playback, history retention, refresh intervals and image generation settings are unchanged.

Recover the original local file through [same-host DSPBridge](SIGNAL.md#local-album-identity-through-dspbridge) for album backgrounds and listening statistics. Keep the processing badge when Unity omits bit depth. Prevent missing playback positions from assigning a new artist to the previous play.

Read optional Unity hints for JPLAY and source. Label recognized local sources Local Server. Older unmarked Unity links retain their DSPBridge label.

Add purple Direct and orange ConvoProxy [route badges](SIGNAL.md) from existing media URLs. No renderer changes, extra polling or telemetry required. Unknown formats stay blank.

Show DSPBridge Unity and stereo PCM format for [explicitly configured Unity endpoints](SIGNAL.md). Leave the player unidentified for opaque media URLs. Existing FIR and Flat marker checks remain in place. No additional renderer polling.

## 2026-12-21

Set `DSP_STATUS_SOCKET` to the private Unix socket of the optional DSPBridge status coordinator to share instance-zero UPnP status reads. The renderer must use the standard control path. Custom control URLs bypass sharing. Missing, invalid or timed-out responses fall back to direct polling. No playback commands are issued.

## 2026-12-18

- Align playback information with the music column in a two-line footer. Keep sparse classical titles and artists together and reserve space for movement timing on detailed cards. Run `python -m unittest test_signal_card` to check placement and footer clearance.

- Return to the current card on a track change, including when two tracks share artwork. Defer a due collage briefly so it cannot cover a newly selected card. Run `python -m unittest test_collage` for simulated transitions and rotation deadlines. These tests do not measure a television’s upload time.

## 2026-12-17

- Bound a blocked artwork step and restoration to a shared three-second service stop window. Repeated signals cannot extend it. Normal artwork updates and manual recovery keep their existing timeouts. A slow TV can leave restoration pending. To reproduce the stop cases, run `python -m unittest test_stop test_poll_cadence test_watchdog`. The tests use a synthetic blocked socket and a shortened deadline, with no live TV.

## 2026-12-13

- Recognize original filenames behind transport suffixes and tolerate typography differences when a specific file or provider track anchors the match. Reject conflicting recordings.

- Preserve Qobuz source order across restarts. Use complete, ordered metadata for movement timing when a saved edition is absent and accept exact work-prefixed JPLAY titles.

- Recover local credits and work timing for unique, verified matches in the same folder when a controller changes the filename. Invalidate cached captions when a local resource changes.

- Support app-local Unicode fonts on minimal systems. Normalize display accents and select a Japanese face for mixed Japanese lines. Reuse font sizes within each rendering thread.

- Optionally skip repeated artist database lookups when the same credits did not qualify. Eligibility is checked again before generation.

- Render album changes once, with optional reuse of one prepared landscape and direct JPEG uploads from memory. Keep setup previews and TV recovery state on disk.

- Added optional Linux `background_nice` for dedicated workers. Display scheduling stays unchanged. Disabled by default.

- Added optional read-only background recovery, verified favorite snapshots and usage receipts. Recheck prior attempts and eligibility before requesting images. Allow large encoded image replies within the existing response limit.

- Added an optional artist roster in private SQLite storage with in-app scheduling, permanent additions, explicit exclusions and a separate opt-in for background eligibility.

- Moved the optional audio service, helpers, tests and naming patch to [DSPBridge](https://github.com/kstirman/dspbridge). Existing installations should migrate service paths before updating.

- Added optional TV diagonal sizing for aligned, full-screen cover grids without trimming album history.

- Added named TV profiles for the command-line bridge. Each display keeps its own artwork history and pairing token. Single-TV configuration remains supported.
- Added an opt-in persistent [DSPBridge service template](https://github.com/kstirman/dspbridge#installation) and a tested, optional ConvoStreamer renderer name patch. Direct output remains available.

## 2026-12-12

### Python bridge and optional Rust decoder

Python still handles network requests, catalog lookups and artwork. The [Rust extension](rust-observer/README.md) can decode changed UPnP metadata inside the Python process. Python remains the default and fallback. Both engines reuse unchanged metadata.

Median CPU time per poll in a synthetic replay on macOS arm64 with CPython 3.14.1 and Rust 1.100.1 in release mode, five rounds of 2,000 polls after warmup.

| Workload | Python | Rust | Reduction with Rust |
| --- | ---: | ---: | ---: |
| Same track without reuse | 61.14 µs | 61.14 µs | 0% |
| Same track with reuse | 34.57 µs | 34.13 µs | 1.3% |
| Track change with five credits | 61.84 µs | 60.64 µs | 1.9% |
| Track change with 100 credits | 538.66 µs | 333.80 µs | 38.0% |

Reusing unchanged metadata reduced Python CPU time by 43.5%. The largest Rust gain came from long credit lists. Small differences vary across runs. [Replay the benchmark](benchmark_upnp.py) using the build instructions above. The replay excludes network delays, database queries, rendering and TV transfers.

### Separate polling and photo improvements

- [Optional six-second steady polling](test_poll_cadence.py) reduced renderer requests from 300 to 106 in a simulated five-minute track. Both cases checked the TV every 30 seconds. Longer intervals can miss quick selections, so two seconds remains the default.
- [Photo queue changes](https://github.com/kstirman/listening-room-frame/commit/158c4a31941ac06671dff89bb32f6d675034e1b5) reduced median CPU time per warm pass from 113.40 to 38.12 ms (66.4%) in five synthetic passes with 10,000 records, 1,250 exclusions, ten queued images, themes off and mocked downloads.

These tests measured processing time and request counts. Power use, electrical noise and sound quality were outside their scope.
