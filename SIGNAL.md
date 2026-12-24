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
