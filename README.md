# Listening Room Frame

Turn a Samsung Frame in Art Mode into a record sleeve for the music playing on your hi-fi. Start a track with your usual controller. Across the room you can see the work, who’s playing, and where this movement fits in the performance.

![Claude Debussy’s La Mer, with Hokusai’s wave against a Turner seascape. Jeux de vagues is highlighted as movement two of three.](docs/images/la-mer.jpg)

*Jeux de vagues* lasts 6:06 in Ernest Ansermet’s recording of Debussy’s *La Mer*. The short gold segment sits between two longer movements. Look closely at the sleeve. Debussy chose [the same wave for the first edition of the score](https://www.metmuseum.org/perspectives/debussy-la-mer).

[Install the bridge](#install) · [Choose a playback source](#choose-your-playback-source) · [Set up the TV](SETUP.md) · [Gallery sources](docs/gallery.md)

The bridge runs on an always-on computer on your home network. It reads the selected playback source, renders a 4K image and sends it to the Frame over its local Art Mode interface. Your hi-fi handles the audio. The display works with your laptop closed.

## On the screen

### Hearing the parts of a whole

A record can contain two symphonies. A player can call both of their finales “Allegro.” The classical view keeps the composer, work, movement, orchestra and conductor together. Here the sleeve lists Beethoven’s Fifth and Seventh, while the strip counts just the four movements of the Fifth.

![Carlos Kleiber and the Wiener Philharmoniker playing the third movement of Beethoven’s Fifth. The 5:09 scherzo is the shortest of the four movements.](docs/images/fifth-3.jpg)

**One performance, four views.** Each row below shows the same strip at the start of a different movement. Segment widths follow the recorded lengths. Gold marks the movement you’re hearing. It stays still until the track changes.

<img src="docs/images/four-movements.png" width="680" alt="Four successive highlights for the Fifth, lasting 7:22, 10:00, 5:09 and 10:50.">

Listen as the scherzo runs straight into the finale. The third segment gives way to the longest one. With an optional album background, a listening note can draw attention to the change in orchestration.

![The fourth movement of Beethoven’s Fifth against a landscape by Frederic Edwin Church. The final segment is gold and the note points out the trombones.](docs/images/finale.jpg)

### When the parts have names

In this example the tracks are named for planets. *Jupiter* is part four of seven, between *Mercury* and *Saturn*. The legend gives every duration, even when the segment is too narrow to hold a label.

![Gustav Holst’s The Planets with Charles Dutoit and the Montreal orchestra. Jupiter is highlighted as part four of seven, lasting 8:01.](docs/images/planets.jpg)

The bridge needs an ordered group with durations to draw the strip. If the grouping is uncertain, it can still show the current track’s length. See [how works are grouped](#track-duration-and-composition-context).

The standard UPnP card uses a charcoal surround and shows the track above the artist and album. An optional saved landscape uses the same type hierarchy with local shading behind the text. Both reserve space for verified movement, part or excerpt timings and the audio signal. The highlighted segment identifies the current part. Its width represents its share of the total duration, independent of elapsed time. Long sequences add a pointer above the selected segment. A selection of excerpts has its own total.

### Between records

The bridge remembers up to 28 recent albums. On displays configured for 60 inches or larger, the current sleeve occupies four cells, with 24 other covers around it. The renderer compares small color samples to skip visually similar repeats. With at least 25 history entries, all 24 surrounding cells extend to meet their neighbors and the screen edges even when some entries share a sleeve. The wall uses distinct art first, then spaces any necessary repeats apart while keeping the current sleeve unique. Each sleeve stays proportional, with a soft extension of its own colors filling any remaining space. Shorter histories, missing current covers and smaller displays retain the regular grid. When playback stops, the bridge can return to the previous artwork after the idle timeout.

![Twenty-eight original sleeves, including Ravel’s Miroirs with Monet’s Water Lilies and Bach’s Sonatas and Partitas with Harnett’s The Old Violin.](docs/images/recent-albums.jpg)

These earlier gallery examples use real compositions, published timings and original sleeve designs made with public-domain art. [Recording and artwork credits](docs/gallery.md) document each pairing. Optional features include [album backgrounds](#optional-album-backgrounds-and-local-listening-counts), [musical connections](MUSICAL-CONTEXT.md) and [idle photos](#idle-photos).

## Choose your playback source

**JPLAY is not required.** The bridge observes the renderer's UPnP AVTransport interface; it does not connect to JPLAY or require an iPad. JPLAY and BubbleUPnP are controllers that can start playback on that renderer. Other controllers may work if their renderer supplies compatible track metadata, but have not all been tested.

| Setup | Current support |
| --- | --- |
| JPLAY or BubbleUPnP controlling a compatible UPnP renderer | Supported by the existing UPnP input |
| [DSPBridge](https://github.com/kstirman/dspbridge) | Select direct or server-side DSP in the controller. Keep the bridge on the final UPnP renderer. |
| Another controller using UPnP AVTransport | Potentially compatible; verify its renderer and metadata |
| Qobuz through that UPnP renderer | Renderer metadata plus best-effort public-page enrichment |
| Local files served by MinimServer | Supported; file-level enrichment is optional |
| Roon Server | Experimental selected-output support; [setup and validation limits](roon/README.md) |
| Sonos room | Experimental read-only input; [setup and validation limits](SONOS.md) |
| Spotify app / Spotify Connect | Experimental account-level current-track input; [authorization and limits](SPOTIFY.md) |

A compatible Samsung Frame and a computer running the bridge are still needed. The computer handles artwork, not music playback. MinimServer and local library access are needed only for the local-library features, not for Qobuz-only playback.

### Adding other music services

The default UPnP input and the experimental Sonos, Spotify and Roon inputs feed the same artwork pipeline. Additional services need their own playback-source adapters. Each adapter should supply playback state, stable provider/album/track identifiers, title, artist, cover location and a source link. Provider-specific IDs must remain separate from Qobuz IDs; missing classical roles or recording dates must remain unknown. UPnP should remain the default so existing installations retain their behavior.

Spotify now has an experimental read-only adapter with PKCE sign-in, token refresh, a nearly full-height cover layout and official attribution. It follows one authorized account across Spotify Connect devices; it does not control audio or add Spotify covers to listening-history collages. See [Spotify setup, access requirements and validation limits](SPOTIFY.md). A real account and physical TV check remain necessary before claiming end-to-end compatibility.

## Features

- Album cover, artist, title, and recording year where available.
- Classical cards with separate composer, work, movement, conductor, ensemble, soloist, and composition date.
- Explicit labels distinguish recording dates from original-release or release-date fallbacks. Uncertainty qualifiers remain visible.
- Persistent, deduplicated 28-album history. Replaying an album moves it to the front. The default collage runs for 15 seconds every two minutes. A new track takes priority over a collage and gets at least 15 seconds before rotation resumes at the default interval.
- Local artwork through MinimServer; Qobuz artwork and track details through public album pages.
- Read-only file tags plus a persistent, per-track enrichment store and protected overrides.
- Respects normal TV mode and manual artwork choices. Restores the previous art after two minutes stopped or paused, or on a normal service stop.
- Reuses current/collage images and removes superseded images owned by this application.

## Status and compatibility

This is an early DIY release extracted from a working listening-room installation. It has been used with a Samsung QN65LS03AAFXZA, a CM5 Diretta UPnP renderer, MinimServer, and a Fedora NUC. The public package has automated tests; its generalized configuration has not been tested on another complete installation.

You need Python 3.10+, a compatible Samsung Frame reachable on your local network, and a renderer exposing UPnP AVTransport, a Sonos speaker with the optional SoCo dependency, or a Roon Server with the optional Node.js extension. Local metadata extraction additionally needs `ffprobe` from FFmpeg and access to the library files. Linux/systemd is the documented deployment target. A NUC is not inherently required, but other hardware and operating systems have not been validated.

Known limitations:

- The setup page supports TV and Sonos discovery. UPnP renderer and MinimServer endpoints need manual configuration.
- Renderer service paths and metadata vary. The default AVTransport path matches the tested renderer. Use `renderer_control_url` for a different full control URL from the device description.
- MinimServer's `0$items` browse support and file URL mapping are assumed. Set `library_resource_prefix` to the exact URL path prefix preceding library-relative filenames.
- Qobuz integration parses public pages, not an authenticated catalogue API. Markup changes, region restrictions and missing credits can interrupt enrichment. Qobuz recording/composition dates are not comprehensively available.
- Multidisc history grouping depends on consistent album titles and recognizable disc directories; it is not universal release identification.
- Samsung firmware and Art Mode APIs vary. Switching uses the TV's normal image selection; there is no programmed crossfade. The bridge checks Art Mode directly because the TV can report standby while displaying artwork. It does not wake the TV or switch it into Art Mode.
- Missing artwork restores the previous TV art. There is no automatic artist-portrait search.
- Dates and other supplied metadata require source review. A populated field does not prove correctness.

## Set up in your browser

The optional [local setup page](SETUP.md) guides you through five setup steps, then opens a listening console with the actual generated TV image, signal indicators and a browsable record-sleeve rack. It distinguishes prepared images from timestamped TV selection confirmations. It can discover TVs and Sonos rooms, save your choices, check the connection, show a test image, start/stop the display and enable Linux user-service startup. It also provides a [local API](SETUP.md#local-api-for-tools-and-assistants) for assistants. Sonos has the guided setup path; Roon extension pairing and advanced UPnP configuration still need their source-specific steps. Installation still requires a terminal; an AI subscription is not required.

## Set up or troubleshoot with Codex

Download/clone this repository and open its folder as a local project in Codex. Run the task on the artwork computer, or give it ordinary SSH access to that computer with verified host keys. A cloud-only task cannot discover devices on your home network. See the [official local-project instructions](https://learn.chatgpt.com/docs/projects#use-local-projects-for-folders-and-codebases) for attaching the folder and checking the task's access.

Paste this setup request, replacing the bracketed details:

> Set up Listening Room Frame from this repository on [this computer / my artwork host]. Read README.md, SETUP.md and the guide for [Sonos / Roon / UPnP]. Inspect existing artwork services first and preserve their configuration and original-art state. Install the project dependencies in a virtual environment, start the local setup interface, discover devices, and let me choose the TV and room. Verify the TV model and help me approve its connection on the TV. Save private settings outside Git. Show a reversible test image, verify artwork and track changes, and configure automatic startup on a supported host. Explain any manual steps and distinguish tested behavior from assumptions. Do not change music playback, router settings or audio services, and do not obtain administrator credentials for me.

For configuration changes:

> Use the local setup UI/API described in SETUP.md to change the selected room/source to [my choice]. Inspect the saved configuration and running service first. Stop the artwork worker before saving changes; preserve restoration state and keep the original configuration recoverable. Verify the new source, then resume the display. Read any API token locally without printing or pasting it into chat. Do not run two artwork services against the same TV.

For troubleshooting:

> Diagnose why Listening Room Frame [describe the symptom]. Read SETUP.md and inspect the saved source, service status, latest API operation result, playback timestamp, private worker log and TV connection. Determine whether discovery, source metadata, artwork retrieval, TV authorization or display selection is failing. Start with read-only checks, keep audio playback untouched, and do not delete tokens or restoration state. Redact credentials, signed URLs, device identifiers and listening history from anything shared publicly. Make a minimal fix if needed, run the relevant tests and report what was verified versus what still requires my observation.

Use a locally running task with the access needed for the job; granting filesystem access does not automatically grant network or SSH access. You may need to approve network access, accept the TV prompt yourself, or personally perform an administrator-only host setup step. Do not paste passwords, TV tokens or the setup API token into the conversation. Existing `config.json` belongs to the direct bridge; the browser manager keeps its separate config under `~/.local/state/listening-room-setup`. Codex should follow the documented API rather than guess endpoints. Other local coding assistants can use the same repository guides and API.

## Install

Install Python using your operating system's package manager. Install FFmpeg only if you want local audio-file metadata extraction, then:

```sh
git clone https://github.com/kstirman/listening-room-frame.git "$HOME/listening-room-frame"
cd "$HOME/listening-room-frame"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp config.example.json config.json
```

For Roon, use [the Roon setup guide](roon/README.md) and `config.roon.example.json` instead. It needs no renderer or MinimServer settings. Existing configurations default to UPnP.

Edit `config.json` for UPnP:

- `tv`: Frame hostname or IP. `tv_model`: exact model identifier expected by the safety check.
- `upnp_observer`: defaults to `python`. An [optional Rust decoder and offline comparison](rust-observer/README.md) are available for UPnP.
- `renderer`: renderer HTTP base URL. Optionally set `renderer_control_url`.
- For local-library playback, `minim_control`: actual MinimServer ContentDirectory control URL, including its server UUID.
- `local_art_hosts`: allowed local hosts serving playback resources and covers; list hostnames/IPs without schemes or ports.
- `library_root`: filesystem location of your music, as seen by this process.
- `library_resource_prefix`: matching MinimServer resource URL path prefix. The example defaults to `/minimserver/*/AudirvanaLibrary/`.
- Timing/history settings: seconds and number of distinct albums. Keep `history_limit` at 28 for the intended layout.

### Accented names and Japanese titles

Pillow's built-in fallback can leave gaps in names and titles. For predictable
coverage on a minimal installation, place a licensed copy of DejaVu Sans at
`fonts/DejaVuSans.ttf` next to `layouts.py`. For Japanese, also place Noto Sans CJK
Regular (Japanese face first) at `fonts/NotoSansCJK-Regular.ttc`. Keep their license
notices there. These files are optional, local and excluded from version control.
Restart the bridge after changing them.

The bridge also checks common system locations and falls back to Pillow if it
cannot open a suitable file. Lines with kana or ideographs use the Japanese face
when available. Accents are composed for display only. No font covers every script.
After installation, check the selected faces from the bridge environment with
`python -c "import layouts; print(layouts.font(56, 'Étude').getname(), layouts.font(56, '東京').getname())"`.

### Reducing repeated image work

Two optional settings in the bridge configuration work independently. Both default
to `false`. Restart the bridge after changing either setting.

- `"cache_album_background": true` retains one prepared 4K background and sleeve
  in RAM, about 32 MiB plus temporary working space. The bridge checks the encoded
  images on each render and draws fresh track information and timing. Changing the
  album, display, geometry or source bytes invalidates the prepared image. Inputs
  over 8 MiB each bypass the cache. This helps subsequent tracks on an album with
  a landscape. It does not shorten the first image request.
- `"memory_uploads": true` sends the final card, collage or idle photo as JPEG bytes
  directly to the TV. The setup console still writes its previews. Original covers,
  saved landscapes, usage receipts and selection recovery state stay on disk.
  Set this option back to `false` for workflows that consume the standalone bridge's
  transient JPEG files. Existing files may be stale while memory uploads are active.

Neither setting changes image generation eligibility or the polling interval.

For installations using the artist roster, `"reuse_artist_misses": true` skips
reopening SQLite on each poll after one unsuccessful match for unchanged credits.
It defaults to `false`. The bridge keeps one negative result in memory and checks
the roster file's identity and timestamps before reuse. Concurrent writes, WAL
files and uncertain reads bypass the optimization. Favorites and newly arrived
artwork are still checked. The generation worker checks eligibility independently.

### Background CPU priority on Linux

Set `"background_nice": 10` in the private configuration and restart the bridge to give
other work preference when CPU time is scarce. This applies to catalog refresh,
metadata research, the artist roster, album generation and photo prefetch. It leaves
the display loop, renderer polling, CPU affinity and request eligibility unchanged.
Background results may arrive later under load. This setting does not cap CPU use
or guarantee energy savings.

Choose a whole number from 1 to 19. Higher values give workers less priority.
Workers already running at a higher nice value keep it. Unsupported platforms,
invalid values and denied adjustments leave scheduling unchanged. To undo, remove
the key or set it to `0` (the default) and restart the bridge.

### Reducing renderer requests

The standalone bridge and its systemd service wait once between polls. A local socket pair lets a shutdown signal interrupt that wait without a network connection. The optional setup manager has its own polling loop.

For UPnP, try `"poll_seconds": 2` and `"upnp_steady_seconds": 6` in the private configuration. Once the same track is advancing normally and the display is stable, the bridge can wait longer between requests. It shortens the interval for TV checks, collage deadlines and the predicted end of a timed track. It keeps checking elapsed position. Missing timing, a detected seek or a new track returns it to the usual interval.

A manual skip or pause can take up to the longer interval plus processing time to appear. Very short tracks may be missed. Choose a whole number from 2 to 10 seconds that exceeds the normal polling interval, or remove `upnp_steady_seconds` to restore fixed polling. Either decoder works with this option.

In [a simulated five-minute track](test_poll_cadence.py), switching from two-second polling to the six-second option reduced renderer requests from 300 to 106. Both runs checked the TV every 30 seconds. These counts cover the two AVTransport calls per playing poll. They exclude TV, artwork and catalog traffic.

### Switch between TVs

For a bridge launched with `--config`, you can replace the two TV fields in your private configuration with this fragment. Keep the rest of the playback configuration as it is.

```json
{
  "active_tv": "main",
  "tv_profiles": {
    "main": {"tv": "main.local", "tv_model": "REPLACE_MAIN_MODEL", "tv_size_inches": 65},
    "test": {"tv": "test.local", "tv_model": "REPLACE_TEST_MODEL", "tv_size_inches": 55}
  }
}
```

Optional `tv_size_inches` sets the screen diagonal per profile or at the top level. A profile overrides the shared value. The 4K collage uses up to 7 × 4 cells at 60 inches and above, 5 × 3 at 48–59 inches and 4 × 2 below 48 inches. With fewer covers it uses the newest complete grid and keeps the rest of the history. Soft color fills unused space around each uncropped sleeve. Omit the setting for the original collage. Single-album and photo layouts are unchanged.

Stop the bridge and confirm the previous artwork was restored before switching. Set `active_tv` to the desired profile and start the bridge. Only the selected TV is contacted. If it is unavailable, the bridge waits for that TV. Pair each TV if prompted. Use stable addresses and the exact reported models.

Each address and model pair has a separate `displays/<hash>/` directory for the pairing token, artwork IDs and display history. The music catalog and cover cache stay shared. A new pair starts with empty display state. Back up the complete state directory before converting. Existing single-TV configurations retain their original state and token paths. The graphical setup tool continues to manage a single TV.

See the [changelog](CHANGELOG.md) for measurements. [DSPBridge](https://github.com/kstirman/dspbridge) is a standalone Linux service integration for Michael Glad’s ConvoProxy and ConvoStreamer. Both projects work independently. If you use them together, configure Frame to observe the final renderer.

### Start the bridge

With music playing and the Frame in Art Mode, run in the foreground:

```sh
.venv/bin/python bridge.py --config config.json --state-dir "$HOME/.local/state/listening-room-frame"
```

Accept the TV's connection prompt if shown. Confirm the correct cover appears. Stop with Ctrl-C and confirm your previous art returns. The service never powers on the TV, switches its input, or controls audio playback.

### Run automatically on Linux

The supplied unit expects the checkout and virtual environment at `~/listening-room-frame`:

```sh
mkdir -p "$HOME/.config/systemd/user"
cp frame-art.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now frame-art.service
journalctl --user -u frame-art.service -n 30
```

For operation without an interactive login, enable user lingering according to your distribution's instructions. Reboot and verify service startup and actual TV behavior on your installation.

Stop with `systemctl --user stop frame-art.service`. Keep the state directory: it contains the original art ID needed for restoration. If the TV was unreachable at shutdown, restore later with:

```sh
.venv/bin/python bridge.py --config config.json --state-dir "$HOME/.local/state/listening-room-frame" --restore
```

## Metadata cleanup tools

These tools support a reviewed cleanup workflow; they do not automatically research and correctly identify every recording.

1. Inventory tags and embedded/folder artwork without changing audio:

```sh
.venv/bin/python library_enrich.py --library-root /path/to/music
```

This writes `inventory.json` and extracted cover copies beneath `/path/to/music/.listening-room-metadata/`. It does not publish covers into MinimServer or change your audio tags. Extracted cover storage is not automatically pruned.

2. Report missing fields, including classical tracks identified through overrides:

```sh
install -d -m 700 "$HOME/private-metadata-review"
(umask 077 && .venv/bin/python metadata_tools.py --library-root /path/to/music audit > "$HOME/private-metadata-review/metadata-audit.json")
```

Missing conductor, ensemble or movement fields may be inapplicable; review the candidates. Composition dates describe the work/version, not the recording session. Identify recording editions before borrowing metadata from another catalogue.

3. Research gaps and write a proposal, with provenance for each field:

```json
{
  "tracks": {
    "Artist/Album/01.flac": {
      "fields": {"recordingDate": "1959", "compositionDate": "c. 1783"},
      "provenance": {
        "recordingDate": "Original booklet, page 4: recording sessions in 1959",
        "compositionDate": "Publisher catalogue URL and version identification"
      }
    }
  }
}
```

4. Apply reviewed additions:

```sh
.venv/bin/python metadata_tools.py --library-root /path/to/music apply proposal.json
```

The tool fills empty fields only, preserves populated enrichment fields and `track-overrides.json`, backs up an existing database, and atomically replaces `enriched.json`. It never edits audio files. Run one metadata writer at a time. Restart the display service after editing metadata to clear its track-detail cache.

Local enrichment applies only to matching local file paths; it does not automatically transfer to Qobuz editions. `recording-dates.json` and `work-dates.json` are empty extension registries. The date tests illustrate their schemas using public music facts.

Making art available to JPLAY is a separate step: install a reviewed cover sidecar using the naming rules for your MinimServer configuration, rescan MinimServer, then refresh JPLAY's library. This public release deliberately excludes the original installation's album-specific publishing scripts.

## Storage and privacy

TV state, authorization token (if issued), current images and recent covers live in the selected state directory. Recent cover history is capped and superseded application-owned TV images are cleaned up. Inventory/extracted covers and metadata backups are separate and are not size-capped.

Keep `config.json`, state, tokens, library inventories, enrichment databases, downloaded artwork/booklets and private research out of Git. The repository contains no music files. README screenshots include album artwork to illustrate the display; operational artwork caches are excluded. Album/track IDs are used for public Qobuz lookups; signed playback URLs are not submitted to Qobuz by this application. The app reads local audio tags, not audio playback data.

The metadata commands restrict `.listening-room-metadata` directories to mode `0700` and files to `0600`, and reject existing artifacts owned by another user. Shell redirection happens before Python can set its private umask, so create audit and proposal files only in an owner-only directory and use `umask 077` in the shell that writes them.

## Tests

```sh
.venv/bin/python -m unittest discover -v
```

Tests use fake TV/network objects and temporary metadata fixtures. They cover restoration, manual selections, collage timing and uniqueness, local resource matching, date semantics, and preservation of reviewed metadata. Passing tests do not certify another TV model or firmware.

## Project layout

- `bridge.py`: playback watcher, artwork resolution, TV lifecycle and collage scheduling.
- `layouts.py`: 4K album, classical and collage images.
- `classical.py`, `dates.py`, `library_metadata.py`: metadata interpretation and local enrichment.
- [Catalog authority and recovery](docs/catalog-authority.md) explains the optional migration to SQLite-owned reviews, portable-tag reconciliation and exact edition artwork.
- `library_enrich.py`, `metadata_tools.py`: inventory, field audit and reviewed additions.
- `frame-art.service`: optional systemd user service.

Independent community project; not affiliated with Samsung, Qobuz, MinimServer or JPLAY. See `LICENSE` for the application license. Third-party libraries, media and metadata retain their own terms.

### Recovery from stalled TV requests

The Linux service bounds each complete artwork update to 120 seconds, including TV cleanup. A stalled operation logs only stack locations (no source text or local values) and exits unsuccessfully so the supplied service restarts it after 30 seconds. During a service stop, the current update and automatic restoration share up to three seconds from the first stop signal. If a TV call stalls, the worker exits with a recovery notice and keeps the last saved state. Use `--restore` for a separate restoration attempt with a 30-second limit. Standalone runs exit on timeout and need to be started again manually.

This also covers TV event streams that keep a socket active without delivering the requested response. Recovery uses the existing saved artwork state; an upload interrupted before its returned ID is saved may leave an orphan image on the TV. The deadline is a recovery safeguard, not proof of the cause of every display freeze.

Transient update failures retry after five seconds so an old album does not remain displayed for a full minute after a brief connection error. Each retry polls playback again. Error diagnostics identify the operation phase; playback changes log hashed track/album identifiers and transport state, never signed stream URLs or raw metadata. These distinguish changing renderer metadata from a stalled display without exposing source credentials.


### Track duration and composition context

Cards show the current track's total length when supplied by UPnP, Sonos,
Roon, a Qobuz album page, or local file metadata. Unknown/live-stream lengths
stay blank. There is no elapsed-time animation or extra per-second TV update.

For Qobuz through UPnP, an ordered, fully timed work group adds a static
movement strip: segment widths reflect durations, the current movement is
highlighted, and a numbered legend gives each length. This works across albums;
there are no album-specific rules. Grouping requires a shared work heading or
explicit work-and-numbered-movement titles, consecutive numbering from one,
and lengths for every listed movement. Adjacent classical tracks sharing an exact
`Work: section` prefix and composer can also form unnumbered parts, labeled
“Part X of Y.” Standalone colon titles, pop titles, duplicate sections and gaps
in explicitly numbered movements do not qualify. Repeated headings remain separate,
except that explicitly labeled audience-noise/applause tracks of at most two
minutes can be bridged within one numbered performance. This requires an exact
work heading, identical composer/performer credits, the same disc, valid lengths,
and consecutive movement numbers starting at one. Audience tracks are omitted
from movement counts and musical durations; other intervening tracks stop grouping.
Incomplete or ambiguous groups omit the movement strip. A unique album/artist/
track/duration match still supplies the track's verified credits, including for
single-track works; an ambiguous recording match supplies no borrowed credits.
Numbered movement groups
are limited to16; explicitly named part groups can contain up to128 tracks.
Numbered pieces such as “No. 2 in C Major” inherit an explicit work heading
and show “Part X of Y,” including sets of up to128 pieces. Opus groups and
repeated headings stay separate; incomplete numbering suppresses the strip.
Bare tempo titles such as “Andante sostenuto” can also inherit an explicit
work heading and form ordered parts. Independent named pieces end that
inheritance; no work is inferred from a tempo title alone.
The strip describes the album's listed work sequence, not shuffle/queue order.

Sonos and Roon currently provide duration only: their now-playing adapters do
not supply a complete composition catalog. Local files with reviewed work and
composer entries in `.listening-room-metadata/enriched.json` can show composition
context too. Only matching files are probed (bounded and cached), then separated
by album/recording artist and ordered by disc and track tags. Legacy album names
ending in a disc number are supported. Missing lengths, duplicate track positions,
numbering gaps or ambiguous recordings suppress the strip. Numbered movements use
“Movement”; unnumbered opera tracks use “Part.” Long works retain proportional
segments and a whole-work duration rather than an unreadably long duration legend.
This is whole-work context, not act/scene inference; missing acts are not guessed.
Roon users must update/restart the Node extension as well as the Python bridge
for lengths to appear. Older extension snapshots remain compatible.

Metadata references: [Roon transport length](https://roonlabs.github.io/node-roon-api/other_node-roon-api-transport_lib.js.html),
[SoCo current-track fields](https://soco.readthedocs.io/en/latest/api/soco.core.html#soco.core.SoCo.get_current_track_info).

For a reviewed local recording whose disc names or movement numbering are
inconsistent, per-track enrichment/overrides can supply `composition_group`
(a recording-specific string), `composition_index` (one-based order across the
whole work), and `composition_count` (total parts). Every part must be present,
uniquely numbered from 1 through the total, and have a known duration and matching
work/composer. These explicit groups display “Part X of Y”; do not reuse a group
identifier for different performances. This does not change audio-file tags.

### Sources without catalog IDs

Some UPnP sources, including Audirvana proxy streams, omit Qobuz catalog IDs.
An optional `reviewed_catalog_albums` configuration list can link a verified
recording using exact `album`, `artist`, and `qobuz_album_id` values. Enrichment
requires one unique matching track title and duration within one second, plus
an ordered work group with complete durations. Missing or ambiguous matches
leave the normal display intact. This is a reviewed mapping, not automatic
search; keep personal mappings in private configuration. Audio playback and
artwork-source selection are unchanged.

### Shared private music catalog

`music-catalog.sqlite3` in the artwork state directory is the permanent metadata
catalog. JPLAY/Qobuz IDs and Audirvana discovery both write complete parsed album
track lists and read saved editions. Local files use indexed current tags plus
reviewed enrichment and protected overrides. Source edition IDs, local file
identities, work fields and recording/release dates remain distinct: title
similarity never merges performances. Exact recording checks still apply.

The database keeps parsed source credits, provenance, reviewed source documents,
and resolved display facts. It does not contain audio, cover images or stream
credentials. It is private (0600), must be backed up, and must never be published.
The legacy `catalog-cache.sqlite3` is copied idempotently and preserved for rollback.
Old cache entries without a known edition ID remain usable by exact metadata;
sharing by an explicit edition ID requires that ID to have been learned.

If a trusted local server sends a missing filename under the configured library
prefix, Frame can recover display details from a unique indexed track in that
same folder. The title, album, complete artist credit in order and duration
(within one second) must agree. The file must still match its saved size and
timestamp. Existing files, retired paths and ambiguous copies do not get this
substitution. This lookup cannot authorize image generation or change playback.

Some servers append a suffix after the complete audio filename. Frame checks
that original name in the same folder first. A unique catalog path or an exact
provider track ID allows typographic differences in quotes, dashes and spacing,
including composed and decomposed accents. Local movement titles may include
their recorded work heading. The comparison preserves accents, movement numbers
and versions. The original catalog spelling remains available for display.
Conflicting filename evidence blocks substitution from another file.

For a Qobuz track without a saved edition, Frame can also recover work timing
from an existing single-disc JPLAY import with consecutive track numbers or
a complete Qobuz response with saved source order. It checks the provider IDs,
album, work, composer, title and duration. Older unordered responses and
multi-disc imports without verified order still provide individual facts.
The bridge does not need a running desktop app to read its saved catalog.

Seed local metadata before installation with the existing artwork Python environment:

```sh
python music_catalog.py --database /private/state/music-catalog.sqlite3 \
  --library-root /private/music --legacy-cache /private/state/catalog-cache.sqlite3
```

This reads file tags and durations without changing audio. Later playback-triggered
background refreshes check local files and reviewed documents every 15 minutes;
only new or changed audio files require probing. Removed/changed files cannot
match stale indexed facts. Original reviewed files remain the editing authority
and are preserved. All available parsed credits are retained, but unknown dates,
roles and instruments stay unknown. Generic track credits can supply songwriters,
explicit instruments, producers and engineers; reviewed liner notes take priority.

### Automatic Audirvana recording matches

Audirvana UPnP proxy streams of any genre now trigger a background search of Qobuz's
public album catalog. Only the album title is sent in the search query; album and
artist must match (ignoring case/spacing), then one unique track title and duration
within one second must identify an edition. Multiple matching editions, incomplete
work sequences and lookup failures retain the fallback display. Search is limited
to twelve exact-title candidates, one job at a time, with bounded network timeouts.
Successful album catalogs are cached in memory for 30 minutes and privately in
`music-catalog.sqlite3`, so service restarts and repeat albums can reuse them
immediately. Catalogs older than seven days refresh in the background while
their saved matches remain usable; a failed refresh preserves the prior catalog.
Saved records have no album-count eviction; exact artist,
track, duration, and ambiguity checks still run on every lookup. Failed searches
are not persisted and retry after five minutes. Pending cards say “Looking up
work and credits…”; completed lookups invalidate the detail cache on the next
playback poll, without waiting for the ten-second retry bucket.
No credentials or audio are sent, and no playback controls are used.

Set `auto_catalog` to false to disable online discovery. Other UPnP sources can
opt in with `auto_catalog_other_upnp: true`; direct catalog IDs, reviewed mappings,
and local composition context take priority. Matching uses the same track and
work grouping as those existing paths. A classical title such as “Cycle: No. 5,
Section” still displays the work and known part without inventing a total or strip.
The listening console reports searching, matched, ambiguous, incomplete or
unavailable context. A verified `reviewed_catalog_albums` entry remains the way
to resolve a specific edition when automatic matching is ambiguous.

### Reuse reviewed local metadata with Audirvana

Audirvana proxy playback first checks the existing local
`.listening-room-metadata/inventory.json`, `enriched.json`, and
`track-overrides.json`. Original or reviewed title, album and artist must match;
the candidate file must still exist inside `library_root`, its current identity
must match, and its measured duration must be within one second. Only a unique
file is accepted. At most eight candidates are probed, with cached results and
metadata-file change detection; there is no full-library audio scan.

The matched file uses the same reviewed composer, work, movement, performers,
dates and composition ordering as MinimServer/JPLAY. Local corrections take
priority even if the work sequence is incomplete. Ambiguous copies or unreadable
candidates withhold online replacement. A recording absent from the local index
can still use automatic online discovery. Missing inventory entries need the
normal metadata inventory workflow; the bridge does not edit tags or rebuild the
library. The listening console distinguishes reviewed local matches from ambiguous
local copies. Disabling online discovery does not disable local metadata reuse.

### Shared local artwork and portable imports

Audirvana proxy tracks that uniquely match a reviewed local recording now reuse its reviewed Frame artwork mapping as well as metadata. Original and reviewed album titles, MinimServer escaping and multidisc keys are supported. Ambiguous recordings or conflicting cover mappings retain the controller's artwork. Artwork hosts remain restricted by the existing allowlist. Existing cached Audirvana covers refresh when their selected artwork URL changes.

For new uploads, [portable intake](intake/README.md) prepares reviewed tags and embedded covers in copies, preserves originals, and verifies unchanged decoded audio. This makes approved information available to players without requiring their access to the Frame correction database. Player-specific field visibility and library refresh still require verification; existing library files are not rewritten.

Audirvana local matching also accepts exact reviewed conductor, orchestra, or soloist credits when the controller presents one of these as the artist. Album, title, duration and unique-file checks remain mandatory; partial names and composer-only matches are not accepted. Both common album-artist tag spellings are supported.

### Reviewed liner notes

Nonclassical UPnP tracks with reviewed liner metadata use a large-cover / liner-notes layout. Supported fields are `personnel` (a list of `{name, role}` for the current track), `songwriters`, `recordingDate`, `recordingLocation`, `releaseDate`, `originalReleaseDate`, `label`, `producer`, `engineer`, and a short original `note`. Unknown fields are omitted; recording and release dates stay distinct. Classical work/movement display takes priority. Existing source-specific Roon/Sonos layouts remain in place.

Fields can come from per-track enrichment or a private JSON file configured as `liner_notes_file`. Its `albums` list contains exact `album`, `artist`, `review_status: "reviewed"`, evidence `source`, optional album `fields`, and `tracks`: each track requires exact `title`, `duration_seconds`, and its own `fields`. A single title/artist/album/duration match (within two seconds for catalog rounding) is required. Album-wide personnel are never labeled as track credits. Keep researched records outside the public repository. Set `liner_notes_enabled: false` and restart the artwork service to restore the prior layout. File edits take effect on metadata cache refresh or artwork-service restart. A record should preserve source, review date and edition uncertainty outside display fields.

### Idle photos

The optional photo playlist begins after the existing pause/stop grace period and returns to the current music card when playback resumes. It only operates in Art Mode. TV power/input controls are never sent. Manual artwork changes suspend photos until another music session; stopping the artwork service restores the prior art if the current image still belongs to the bridge.

Keep the playlist and images in a private directory outside this repository. Configure:

```json
{
  "idle_photos_enabled": true,
  "idle_photos_file": "/private/photo-cache/photos.json",
  "idle_photo_interval_seconds": 120
}
```

The manifest contains `photos: [{"file": "images/example.jpg", "date": "2001-01-01", "date_source": "EXIF DateTimeOriginal", "location": "Example city", "location_source": "Reviewed photo information"}]`. Paths must remain inside its directory. Dates and places without provenance are omitted. Images honor EXIF orientation and render at 3840×2160; landscape images fill the screen with a centered crop, while portraits retain their full composition against a dark surround. Unknown dates/places are never guessed. No automatic historical chart captions are generated.

For a Google Photos shared album, save the shared link in a private text file, then explicitly import it:

```sh
python import_photos.py --album-url-file /private/album-url.txt --destination /private/photo-cache
```

This is a bounded, unofficial shared-page import, **not an account sync**. It imports up to the first 300 media records, skips videos, and reports `more_available` when the album has later pages. It does not claim complete album coverage or automatically import future additions. Repeat the explicit import to refresh that initial page; reviewed location captions and existing cached photos are preserved. A failed/empty import retains the previous playlist. Shared-page changes can break the importer; a manually prepared manifest remains usable offline. Google Photos API shared-album access was removed in the [2025 API changes](https://developers.google.com/photos/support/updates).

Catalog matching also accepts exact per-track MainArtist credits when the album's lead artist differs. Search candidates with omitted edition subtitles still require an exact full album heading before use. Classical opera acts stay under the whole work; a single missing catalog number is bridged only when both adjacent tracks agree on work, composer, scope, and act. Duplicate sections, conflicting works, incomplete timing, and ambiguous recordings continue to fail closed.


### Photo presentation and variety

Idle photos now rotate across capture dates, with equal weight per date so a large
burst does not dominate. The last 100 photo selections and seven dates persist in
private state. When available, one third of selections favor the same day or a
14-day seasonal window in earlier years; recent-history avoidance takes priority.
Only the imported cache is eligible; the shared-page importer still reports partial
coverage and does not fetch subsequent album pages.

In ordinary rotation, landscapes fill the 4K screen using a centered crop.
Single portraits retain their full composition against a dark surround.
Sourced dates and places appear at lower left over a soft gradient.

The importer's optional `--original-metadata` flag reads EXIF capture dates and GPS
before resizing; install `pillow-heif` in the import environment for HEIC originals.
Unsupported originals leave display import working. GPS remains private metadata;
this importer performs no network geocoding and does not invent place names.
EXIF capture dates are retained separately from the shared album's displayed date,
which can reflect user corrections. Never publish photo manifests or metadata.


### Whole-album metadata index with a small photo queue

Enable `photo_stream_enabled`, set `photo_stream_url_file` to a private text file
containing your shared album link, and set `photo_stream_dir` to a private directory
outside the source checkout. The existing `idle_photos_file` can remain as an
offline fallback. Install optional HEIC support with
`pip install -r requirements-photos.txt` in the artwork virtual environment.

A background worker follows the shared website's continuation requests, indexes
metadata in SQLite, and fetches only selected photos. It runs a recent-page check
at startup/every four hours and a complete weekly reconciliation. Older additions
may require the full pass. Only a completed scan can retire missing records; failed
or incomplete scans retain prior membership and back off for fifteen minutes.
Expired image links request a bounded full metadata refresh.

The default queue is ten upcoming images plus the current image, under a128MiB
disk budget. A brief overlap of at most one previous queue protects in-progress
rendering. The worker evicts old image files but retains extracted EXIF and sourced
place captions. It does not download the whole image collection. Failed originals
fall back to display-size images; unavailable GPS is omitted. Render and TV selection
stay on the existing music-aware path, with no network retrieval in the photo
display operation. The initial index and queue preparation are asynchronous.

`status.json` in the private cache reports indexing dates, queue size, disk usage
and sanitized error types. A successful index scan is not proof that every original
photo is downloadable. Unofficial web-page/RPC changes can break discovery.

Set `"photo_prefetch_idle_only": true` to defer shared-album refreshes and
photo preparation during music. The bridge reuses its existing playback query.
After at least ten seconds stopped, paused or without media, work can start on
the next worker tick (normally every 15 seconds). Unknown or failed playback
queries hold preparation. A request already in progress can finish. Local
exclusion checks continue, and cached photos remain available. After a cold
start, the first photo may take longer to appear. The default is false.

Optional `photo_places_file` accepts a GeoNames populated-place CSV with columns
`lat,lon,name,admin1,cc` (the reverse_geocoder project's `rg_cities1000.csv` format).
Place matching stays offline; captions say “Near” and omit matches over25miles.
Data attribution: [GeoNames](https://www.geonames.org/) under CC BY; obtain the
dataset separately and keep photo GPS/private metadata out of the public repository.
The web pagination request format was checked against the referenced open-source
implementation in THIRD_PARTY_NOTICES.md. No cookies or Google account credentials
are required for an accessible shared link.


### Permanent private photo exclusions

Set `photo_exclusions_file` to a private JSON file with `schema: 1`, `content_keys`, and `media_keys` arrays. Values are lowercase SHA-256 hashes: content keys hash Google shared metadata dedupKey strings; media keys hash album media identifiers. Import these once from an explicitly selected exclusion collection, including items not yet in the display album. Keep the file outside public source. No scheduled exclusion-album access is required.

The index retains content identifiers across refreshes. Exclusions apply before download and manifest display, including the legacy fallback. Missing, malformed, or unreadable configured exclusions and photos without content identifiers are ineligible. A preexisting index needs a complete metadata refresh or verified content-key backfill before all allowed images are available. Blocked cached stream images are removed even if marked current. Existing deployments should stop the artwork worker, back up and migrate the index, sanitize queued/fallback manifests and display history, then restart only the artwork service. Originals and Google album membership are never modified.

This matches exact Google content identities; edited copies with different identities and omissions from the selected exclusion collection are not automatically recognized. Any future personal-photo collage must use the same eligibility check.


Portrait photo rotation groups two or three eligible prepared portraits side by side, using equal full-height halves when both photos can retain at least 84% of their area. Other groups keep their original proportions. Lower-left captions share a baseline and use a serif heading when available. Relative dates appear only on anniversaries. Calendar timelines place the year and, where space permits, month and day under each picture. They omit the footer and allow up to 10% vertical trim. Single portraits use a plain dark surround; landscapes retain the full-screen layout. Companion photos are counted in recent history only after successful TV selection. Grouping uses the existing queue and performs no additional downloads. `idle_photo_interval_seconds` supports a 20-second minimum; the pause grace and music-artwork schedule are independent. This layout is separate from a rolling-history photo collage.

Photo captions retain the verified date and available location, adding completed years elapsed. “On this day” is used only for a matching month/day in a prior year, using the display server’s local calendar date. Future dates receive no elapsed-time claim.

Streaming photo rotation never replays a photo in the persisted recent100entry history merely to fill a portrait group. If the prepared queue has no unseen choices, it holds the current display while the worker refills. Portrait companions must also be unseen; a single portrait is preferred to an immediate repeat.


Catalog matching ignores whitespace-only title differences while preserving words,
punctuation, edition suffixes, duration tolerance and ambiguity checks. Disc
boundaries can continue an explicitly headed work when movements remain
consecutive and credited composer/conductor/ensemble agree. Lettered numbered
sections retain their source heading. Verified releases labeled “excerpts” show
an excerpt selection and its duration, never label that selection the whole work.

For genuinely incomplete source credits, an optional private `catalog-repairs.json`
beside the service source is imported into the shared SQLite catalog. Each reviewed
correction requires a source URL, exact album and ordered track IDs, original titles,
durations and complete credit strings; any mismatch rejects the entire correction.
Only work, movement, composer, conductor, orchestra and sourced composition-date
fields may change. Original titles and timings remain intact. Keep researched
corrections private; this repository contains only generic logic and synthetic tests.


### Evolving photo montages

Optional offline themes use an existing private analysis SQLite database. Set
`photo_themes_enabled: true`, `photo_analysis_file` to its absolute path, and
`photo_timezone` to your IANA timezone. The analysis database needs
`photo_analysis(content_key, analysis_json)` and `photo_tags(content_key, category, value)`;
visual image kind and local difference hash come from the analysis JSON. This feature
performs no model calls. Missing analysis falls back to ordinary photo rotation.

The bundled 16 story recipes focus on visible actions and recurring rituals, rather
than broad color or composition tags. Each story requires six distinct capture dates
spanning at least three years. Retired recipes cannot return through old photo annotations.
Membership refreshes
when analysis or recipes change, while current album membership and exclusions are
checked again before showing a collage. Calendar recipes use source capture dates;
model place guesses never become verified locations. Initial preparation follows the
normal bounded queue, favoring distinct dates, lower display counts and the last five
years (a soft 60% selection preference when both age groups are available).

After five ordinary photo displays, a six-photo montage can reuse previously displayed
images that share a theme. Theme/family cooldowns and pair counts discourage repetition.
A 28-photo retrospective becomes available after enough unique recent photographs have
actually appeared. The retrospective fills the screen with justified rows, narrow seams,
minimal aspect-ratio cropping and a lower-right caption overlay. Individual date labels
remain on ordinary photos and smaller galleries. Both layouts reuse cached images;
neither initiates 28 downloads.
The cache byte budget still applies, so history availability can delay a collage.
The default 20-second photo interval and playback-resume checks are unchanged.

`photo-themes.sqlite3` in the private stream directory stores recipe membership,
confirmed-display counts, pair counts and the last 28 ordinary photos. Prefetches
never increment views. Counts begin when this feature is enabled. A durable bounded
receipt list lets the background worker retry failed history writes without double
counting. No display history or photo analysis belongs in the public repository.

### Optional photo story mix

Enable the idle photo stream and offline themes above, then set
`photo_story_mix_enabled` to `true` and restart the artwork service. Leave it
off for the original six-picture story planner. The mix uses existing private
annotations, capture dates and confirmed display history. No new analysis
service, online image editor or computer running a review lab is required.

| Screen | Target per 20 displays | Examples |
| --- | ---: | --- |
| Single | 9 | Linked details, a day in three views, less-seen photos |
| Pair | 4 | Posed and candid, a sport in motion and at rest, recurring rituals |
| Story | 3 | Three or four images in a spread or contact sheet |
| Calendar | 2 | The same day ten years apart, anniversaries, a return to a sourced place |
| Retrospective | 2 | The last 28 distinct photos from confirmed fresh selections |

Count screens after the TV confirms selection. Every nine fresh screens,
the planner can reprise the last 28 photos if all remain cached, distinct and
eligible. A cold cache delays the first retrospective. Incomplete groups,
unavailable metadata, small libraries and tight cache limits can change the
mix. The worker uses the existing queue and byte budget. Missing strong
matches yield a single photo. It never downloads an entire year to fill a wall.

Most sequences span three singles. An occasional longer sequence follows
a changing shared detail across up to seven photographs. A full year can
occupy two story slots and a calendar slot as three consecutive four-month
prints. Use a prefetch count of at least four for quartets. A restart keeps
the confirmed position. Removing a photo, correcting a date or updating
exclusions invalidates affected prints. The app checks album membership and
exclusions again before upload and selection.

The planner uses optional visual fields for people, animals, sports,
activities, objects, scenery, subject position and caption space.
Treat them as selection hints. No person identification or guessed place
names are needed. A shared date does not establish a shared event. Titles
come from fixed phrases or local recipes. Sourced place labels retain
their original precision, including approximate names.

Single photos use an open corner when indicated, otherwise a separate
caption area. The small prints retain the full compositions. Their mats
use muted photo colors or warm paper, with occasional monochrome display
copies. Originals and cached source images keep their colors. The
retrospective retains its full-bleed mosaic. The renderer can use a local
`fonts/DejaVuSerif.ttf` with its license notice or fall back to system fonts.


### Private collage review lab

Use `photo_lab.py` to judge whether photos belong together before changing the Frame.
Export a fresh bounded sample on the host with the photo index, existing analysis and
current exclusions:

```sh
python photo_lab.py export --config /private/path/config.json --output /private/path/review-sample --seed 19 --recipes 3
python photo_lab.py serve --root /private/path/review-sample --port 8767
```

Open `http://127.0.0.1:8767`. Export uses read-only source databases, up to 48 recipe
pools with 6–24 photos each and a 128 MiB preview budget. It rechecks exclusions during export,
strips source URLs, downloads only missing bounded previews, and does not write photo
metadata, exposures or TV state. Keep the sample and reviews private. A copied sample can
be reviewed offline on another computer with Pillow and requests installed.

The page makes A/B comparisons with anonymous method labels of the production assembly rule against a seeded
eligible random sample, using the same recipe pool, layout and diversity constraints.
The production rule is invoked in an isolated context with the requested recipe forced
and timing/cooldown gates bypassed; this tests grouping, not end-to-end rotation behavior.
The default first sample covers three recipes, not the whole catalog. Generate another
fresh sample with a different seed to explore other recipes or refresh changed exclusions.

Browse the visible captions or hide a caption for blind review. Inspect per-photo matching tags. Save A/B/both/
neither/unsure, mark individual weak matches and add comments. Cases, seed, exact photo
identities and reviews persist in a separate `reviews.sqlite3`; saved comparisons reopen
unchanged. Review flags are editorial notes, not permanent Frame exclusions. New
comparisons never count as displays and never promote an algorithm to production.
The server binds to loopback only, checks Host/Origin and requires a per-run token for writes.


The private review lab also supports browsing named connection candidates. **Next connection** cycles across different ideas; **Reshuffle this connection** keeps the idea and changes its sample. The caption is visible by default and can be hidden for blind review. To include experimental connections without changing the Frame rules, export with `--connections photo-lab-connections.json --recipes 48 --per-recipe 8`. The exporter derives candidate membership from existing tags, enforces current exclusions and diversity, and caps preview images at 128 MiB. Unsupported ideas are skipped; model matches still need visual review. Use a fresh output folder; older review folders remain intact.

### Durable catalog intake and backups

While playing, the bridge retains a private album and track intake record even
when metadata lookup fails. Candidate edition IDs remain unverified until matched;
intake records do not expire. Spotify retains its existing no-persistence policy.

Audit missing metadata and create a consistent, verified metadata-only archive:

```sh
python catalog_maintenance.py audit --database /private/path/music-catalog.sqlite3 --output /private/path/audit.json
python catalog_maintenance.py backup --database /private/path/music-catalog.sqlite3 --output /private/path/catalog-backup.zip
```

The audit reports review candidates, not proven errors: excerpts and standalone
movements may correctly lack a whole-work strip. Backups contain SQLite, its saved
source documents, restore instructions and SHA-256 checksums. They exclude audio,
photos and application configuration. Keep both outputs private. The backup command
refuses to overwrite an existing archive; scheduling and private cloud upload are
separate deployment responsibilities.

Saved music metadata is permanent. See [JPLAY imports and independent metadata](PERSISTENT-METADATA.md) for MusicBrainz enrichment, offline reuse and local Discogs imports.

### Optional album backgrounds and local listening counts

Set `album_backgrounds_enabled` to `true` to use cached backgrounds under
`album-backgrounds/` inside the bridge's private state directory. An image is
named with the SHA-256 of its exact edition key, plus `.jpg`. Direct releases
use `local:…` or `qobuz:…`. A proxy can reuse a cached background through
a uniquely matched local track or a recognized Qobuz image identifier.
The proxy URL and album name alone cannot identify an edition.
The background is composed around the cover on the left and text on the lower
right, with the focus in the upper right. Replacing a cached image triggers a
re-render without deleting its album history.

Paid generation is separately off by default. To opt in, enable backgrounds,
set `album_background_generation_enabled` to `true` and choose eligible
editions via `album_background_generation_editions`, the optional favorite
inputs or the artist rule below. A verified playback identity is required.
The worker sends the approved album title, artist and available genre,
composition year and recording year to the image API. A newly eligible album
can incur a charge during playback even when the TV is offline.
Supply `OPENAI_API_KEY` to the service privately or set
`album_background_use_key_file` to `true` to use only the service account's
`~/.config/frame-images/openai-api-key` (regular file, mode 0600).
Keep credentials outside the checkout. The key file is read on demand.
An optional, user-supplied portrait at `album-backgrounds/portraits/<same-hash>.jpg`
is sent only for that edition. Use only artwork you have permission to use.
The worker claims a persistent attempt marker before sending a request.
Numerical usage counters go to a private `.usage.json` receipt. Existing
images, receipts or markers suppress retries, including after a timeout.
Review the provider's usage before resolving an uncertain result.

#### Optional recovery and favorites

Keep any earlier collection mounted read-only. Set `album_background_archive`
to the physical absolute path of its image directory. After verifying the
backup and the presence of every expected JPEG, receipt and attempt, record
the following filename digest in `album_background_archive_sha256`.

```sh
python -c 'from pathlib import Path; from album_backgrounds import archive_digest; print(archive_digest(Path("/private/legacy-backgrounds")))'
```

This detects inventory changes, not damaged file contents. If the archive
is missing or its inventory differs, the bridge suppresses purchases and
continues using its writable cache. Back up both directories. New landscapes
go to the private state directory. Legacy portraits are never uploaded
automatically.

To authorize favorites, configure `album_background_qobuz_inbox` and
`album_background_qobuz_account` for complete, checksummed album snapshots,
or `album_background_local_favorites` for an exact track digest map. Use
absolute paths with owner-controlled directories and files. These optional
inputs are snapshots. Update them when favorites change. See
[the synthetic fixtures](test_background_favorites.py) for both schemas.
The worker rechecks eligibility and prior attempts at dispatch. A missing
or invalid input grants no approval through that source. A favorite can
still qualify independently through an explicit edition or artist rule.

Set `playback_stats_enabled` to `true` to record position-confirmed UPnP
listening events to `listening-stats.sqlite3` in the private state directory.
The ledger stores salted track/album identifiers and timestamps, and can
include genre and credits for local summaries. It is not uploaded by this
feature. Neither option requires changing network or TV settings. Keep your
state directory, listening history, credentials and images out of Git.

### Optional artist roster

For a new installation, create a private JSON file outside the checkout.
Use `{"names":[]}` to start empty, or supply full names and optional
role-specific aliases as in this synthetic example.

```json
{"names":["Example Writer"],"aliases":[["composer","E. Writer","Example Writer"]]}
```

Use the same private state directory as the bridge. Initialize once, then
inspect the count and last successful check (Unix seconds) with the second command.

```sh
python artist_roster.py --state-dir /private/state --seed /private/artist-seed.json
python artist_roster.py --state-dir /private/state
```

Enable UPnP listening statistics and set `"artist_roster_refresh_days": 7`
in the bridge config. Set `artist_roster_timezone` to an IANA time zone for
listening dates (default UTC, requires local time zone data). Restart the
bridge after changing settings. The continuous bridge checks on startup,
then every configured number of 24-hour periods (1–365). Zero or omission
disables refresh. A missed interval triggers one catch-up. A failed check
keeps the last successful state and retries in an hour while running.
The bridge uses its existing loop and a short-lived worker. No extra timer,
media scan, network access or image generation is part of refresh.

Artists qualify on **10 distinct recorded albums** over the available history
or **25 confirmed track plays on at least 5 dates in the last 90 days**.
An event counts once per person across roles. Credits can include artists,
performers (including conductors), composers and songwriters. Titles alone
never qualify. Matching uses normalized exact labels and configured aliases.
Only recognized track identities with recorded credits contribute. Some
proxies omit these IDs. Local and streamed editions have separate keys.
Earlier events may lack artist and songwriter fields.

Back up `artist-roster.sqlite3` and `listening-stats.sqlite3` privately using
SQLite snapshots. All additions persist, including when listening changes.
To remove a canonical name explicitly, run
`python artist_roster.py --state-dir /private/state --exclude "Example Writer"`.
An exclusion survives refresh and reseeding. Restore a missing roster from
backup to retain exclusions and all earlier additions.

Setting `album_background_use_artist_roster` to `true` **also authorizes
future paid backgrounds** for eligible credits during recognized playback
when statistics, backgrounds and paid generation are enabled and a key is
present. It defaults to false. A missing or locked roster grants no approval.
An additional option, `"album_background_composer_headings": true`, lets the
background worker use paired classical album and track headings only when
composer credits are missing. This can authorize paid artwork. Both prefixes
must resolve to the same active composer through the private composer alias
table. A repeated work heading around a composer prefix is supported. A single
title, loose name match or unconfirmed edition cannot qualify. The option is
off by default and never writes inferred credits into the library or statistics.

Explicitly approved editions remain independent. Turning off refresh alone
leaves the stored list available. Disable paid generation to stop new requests.
