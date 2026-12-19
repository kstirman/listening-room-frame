# Optional stereo signal strip

The optional two-line panel sits at the bottom right of music cards, below dates and movement timing. Idle photos keep their caption area.

Disabled by default. Enable on a trusted IPv4 LAN with the signal_card configuration object. Set bridges to a map of trusted DSPBridge host:port strings to fir or flat. Use the companion Rust bridge with FRAME_SIGNAL=1. Only the tagged JPLAY paths display the player and profile. These hints indicate the selected route. They are neither authenticated nor an acoustic measurement. Unknown controllers stay unnamed. No controller address or signed source is added to a card.

For direct local stereo playback put unprocessed origins (host:port strings) in the direct list. Direct Qobuz delivery hosts are recognized separately. Bypass means the direct renderer reported PCM bypass. It makes no statement about upstream processing, volume or DAC output. Never list a DSP relay as direct. The first line shows PCM payload rate from stereo sample rate and bit depth, independent of codec or network throughput.

For live transport badges set receiver to a three-element array of local IPv4, renderer IPv4 and an unused integer UDP port. Run signal_sender.py with renderer IPv4, display host IPv4 and that same port under the ordinary renderer journal reader account. It follows diretta-renderer journal events. Only a timestamp, truncated digest of the logged URI prefix, format and mode flag cross the network. Prefixes may coincide. This is display telemetry only. Both clocks must agree. The sender expects an 80-character URI log prefix and the tested stereo PCM bypass messages. A negotiated msMode of 4 is treated as DDS for this SDK. No DPDK flag is inferred from a driver or configuration.

If no matching notification arrives, a matching stereo DIDL resource can still populate the format. Events are best effort. Stop clears cached values. A restart during playback can lose the transport badges until the next track. Disable by removing signal_card, restarting the display service and stopping the optional sender. No additional requests go to the renderer.
