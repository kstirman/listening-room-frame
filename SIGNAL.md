# Optional stereo signal strip

An optional footer aligns with the music column below dates and movement timing. Source and player appear above the PCM format. The processing state and confirmed transport labels sit on the right. Unavailable information leaves no empty boxes. Idle photos keep their caption area.

Disabled by default. Enable on a trusted IPv4 LAN with the signal_card configuration object. Set bridges to a map of trusted DSPBridge host:port strings to `fir`, `flat`, `unity` or `convoproxy`. Use the companion Rust bridge with FRAME_SIGNAL=1. Tagged Unity, FIR and Flat paths identify JPLAY and the source. These hints indicate the selected route. They are neither authenticated nor an acoustic measurement. Unknown controllers stay unnamed. No controller address or signed source is added to a card.

Reserve a dedicated endpoint for Unity and map it to `unity` only while that profile is active. For example, use `"signal_card": {"bridges": {"bridge.local:1234": "unity"}}` with the exact host and port from the media URI. With PROFILE=unity and FRAME_SIGNAL=1, matching juq- and jul- markers show Qobuz or Local Server alongside JPLAY and the blue Unity label. The untagged Rust UUID path carries no controller or original source hint. Frame shows DSPBridge, Unity and the available stereo PCM format. Unity decodes upstream at zero gain. A 24-bit WAV can carry a 16-bit source. The footer describes delivery to the renderer.

The footer identifies the media URL the renderer is currently fetching. The output selected in a controller can change before the next media request.

| Color | Label | Evidence |
|---|---|---|
| Purple | Direct | Recognized Qobuz delivery host or a configured direct origin |
| Orange | ConvoProxy | An explicitly configured original proxy media endpoint |
| Blue | Unity or Flat | Dedicated Unity route or matching Flat marker |
| Green | Correction | Matching FIR marker |

Map the original **media** listener in `bridges`, for example `"proxy.local:1234": "convoproxy"`. An orange badge identifies the relay even in pass-through mode. It makes no claim about filter state or the original provider. When the renderer fetches a provider URL directly, the card shows that route. Direct and ConvoProxy use existing position metadata and need no sender. Without matching format data the format line stays blank.

For direct local stereo playback put unprocessed origins (host:port strings) in the direct list. Direct Qobuz delivery hosts are recognized separately. With optional matching transport telemetry, Bypass replaces Direct. Bypass means the direct renderer reported PCM bypass. It makes no statement about upstream processing, volume or DAC output. Never list a DSP relay as direct. The second line shows PCM payload rate from stereo sample rate and bit depth, independent of codec or network throughput.

For live transport badges set receiver to a three-element array of local IPv4, renderer IPv4 and an unused integer UDP port. Run signal_sender.py with renderer IPv4, display host IPv4 and that same port under the ordinary renderer journal reader account. It follows diretta-renderer journal events. Only a timestamp, truncated digest of the logged URI prefix, format and mode flag cross the network. Prefixes may coincide. This is display telemetry only. Both clocks must agree. The sender expects an 80-character URI log prefix and the tested stereo PCM bypass messages. A negotiated msMode of 4 is treated as DDS for this SDK. No DPDK flag is inferred from a driver or configuration.

If no matching notification arrives, a matching stereo DIDL resource can still populate the format. Events are best effort. Stop clears cached values. A restart during playback can lose the transport badges until the next track. Disable by removing signal_card, restarting the display service and stopping the optional sender. No additional requests go to the renderer.

## Local album identity through DSPBridge

When Frame and DSPBridge run on the same host, Frame can recover the local MinimServer file behind an opaque WAV link. This gives local FLAC tracks the same album, artist eligibility and position-confirmed listening history as direct playback. The signal strip still follows the WAV delivery path. Unity can report its route before the bit depth is known. In that case the PCM format stays blank until matching telemetry arrives.

Use a companion Rust build with `CONFIRM_TRANSPORT=1` and `FRAME_SIGNAL=1`. Configure Frame's `library_root` and `library_resource_prefix` as for direct playback. List each trusted DSPBridge IPv4 endpoint in `signal_card.bridges`, its host in `local_art_hosts`, and the MinimServer **audio** origin on that same host in `signal_card.direct`. A control port alone cannot identify an audio origin. For example, these addresses are for documentation only.

```json
{
  "local_art_hosts": ["192.0.2.10"],
  "library_root": "/srv/music/Library",
  "library_resource_prefix": "/minimserver/*/Library/",
  "signal_card": {
    "bridges": {"192.0.2.10:2001": "unity", "192.0.2.10:2002": "fir"},
    "direct": ["192.0.2.10:9790"]
  }
}
```

For an exact current local or unmarked token, Frame requests `/local-source/<wav-basename>` from the configured bridge. The response must name a file in the configured library. Frame keeps one successful mapping until the link changes or playback stops. Failed requests back off for ten seconds. Qobuz markers skip this lookup. Missing mappings cannot identify a local album by the shared proxy folder.

This adds no renderer requests, grants no new artwork permissions and does not reconstruct past plays. Existing background, artist and statistics settings still apply. Run `python -m unittest test_dspbridge_source test_listening_stats` for offline checks using synthetic tracks.

## Audirvāna through DSPBridge

An Audirvāna processing link uses `aux-` for Unity, `afx-` for Correction or `anx-` for Flat. The final `x` means the bridge did not identify a provider. Frame shows Audirvāna and the processing mode. It adds a source label only when the current renderer URI and the single item’s audio resource agree.

- **Qobuz** requires a canonical HTTPS cover from `static.qobuz.com` or verified Qobuz track and album identifiers. Numeric IDs alone are insufficient.
- **Local Server** requires the same-host artwork and unique current recording match described below.
- Missing or conflicting evidence leaves the source blank. A label does not change play attribution, authorize paid artwork or make a new network request.

If a bridge supplies an explicit `l` or `q` marker, the footer can show Local Server or Qobuz. A marker alone cannot authorize a paid background or a local play.

For local matching, add the exact Audirvāna audio listeners to the existing signal card configuration. Use the bridge host's IPv4 address and the audio ports for your installation. Keep these separate from the remote control port and the direct MinimServer origins.

```json
{
  "signal_card": {
    "bridges": {"192.0.2.10:2001": "unity", "192.0.2.10:2002": "fir"},
    "direct": ["192.0.2.10:9790"],
    "audirvana": ["192.0.2.10:2005", "192.0.2.10:2006"]
  }
}
```

For a current Audirvāna link the same-host lookup returns only `http://<host>:<port>/audirvana/`. It omits the private media path, file ID and query. Frame requires matching renderer metadata, artwork from that service and a single current library file matching the catalog title, album, artist and duration within one second. A catalog match identifies a recording but cannot prove which provider supplied the audio. Missing artwork, conflicting provider evidence, ambiguous recordings or changed files leave local attribution unavailable. Explicit Qobuz links bypass local matching.

Studio can send just the first of two semicolon-separated artist credits. Frame accepts that form only for a single current item with numeric item and parent IDs and same-origin `artwork_<digits>_<digits>.jpg` artwork. Title, album and duration must identify one catalog file before considering the artist. Frame checks the current file and compares the full first credit using the usual catalog normalization. Commas remain part of the name.

For a verified match Frame keeps the usual play threshold and local track and album keys. It records the observed route as `audirvana`. An unknown-provider marker can reuse a cached background but always blocks paid generation. No extra renderer polling is required. Remove the `audirvana` list to disable this lookup while retaining the display label. Check both routes offline with `python -m unittest test_studio_bridge test_dspbridge_source test_signal_card`.
