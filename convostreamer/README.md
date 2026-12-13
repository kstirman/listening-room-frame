# Optional ConvoStreamer playback path

Keep the Frame bridge pointed at the final UPnP renderer for both paths. Choose the output in your playback controller. The bridge reads the renderer’s current track and never selects an audio output.

| Controller selection | Audio path | Frame observes |
| --- | --- | --- |
| Direct (default) | Source → UPnP renderer → audio system | UPnP renderer |
| ConvoStreamer | Source → ConvoStreamer on the server → same UPnP renderer → audio system | Same UPnP renderer |

This is an optional Linux user service adapted from a ConvoStreamer build 1072 trial. Direct playback requires none of these files. The upstream server can handle convolution while a separate renderer continues to feed a Diretta target. JPLAY can select the proxy for local MinimServer tracks or Qobuz. Audirvāna can select it as an output independently. Keep the original output available for comparison.

## Prepare a private trial

Use a dedicated non-root account or your regular music-server account. Obtain the vendor software separately and check its license, binary digest, FFmpeg dependencies and compatibility with your system. No vendor binary, room filters or network rules are included.

1. Verify direct playback and Frame track changes first. Save the controller settings. Configure the vendor app in a private directory on mounted storage outside any served library. Use the vendor UI to select the media server and the final renderer. Start with processing, ReplayGain and resampling off. Stop the app before using the service.
2. Back up the whole deployment privately. Under the trial root, retain the executable at `ConvoProxy-3/convoproxy`, its `var/settings.txt` and a separate copy of those initial settings at `rollback24/settings.txt`. Verify your device identifiers against the intended devices. Never point the proxy back at itself.
3. Copy `trial.py` and `ready.py` to `~/.config/convostreamer/` and the unit to `~/.config/systemd/user/`. Create a private `~/.config/convostreamer/trial.env` with mode 600. Replace every placeholder. Use an absolute path without symlinks. Keep the file outside the repository.

```ini
TRIAL_ROOT=<absolute path to private trial directory>
TRIAL_FS_UUID=<mounted filesystem UUID>
BINARY_SHA256=<verified vendor executable digest>
SERVER_UDN=<media server UUID including uuid prefix>
RENDERER_UDN=<downstream renderer UUID including uuid prefix>
STREAMER_NAME=<advertised proxy name>
TRIAL_START=<fixed Unix start time in seconds>
```

4. On a trusted network, confirm the controller can see the proxy and the renderer can retrieve its streams. Keep the administration interface private. The readiness check expects the local ping on port 8996 and AVTransport description on 8998. Check vendor port assignments before use.
5. Run `systemctl --user daemon-reload` then `systemctl --user start convostreamer.service`. The service has no boot enablement. Each start checks the trial window, storage, executable and configured routing. If processing was active, the helper saves a private copy of the interrupted settings and restores bypass. A restart uses only the time left in the original 24 hours.

## Listen and verify

Select ConvoStreamer in one controller. Check the title, artist, album and cover at the final renderer and on the Frame. The forwarded stream URL can differ from the original. Keep metadata intact and do not add arbitrary media hosts to the artwork allowlist.

Test local and streamed tracks separately. In JPLAY check Gapless for the proxy profile independently of the direct profile. Leave compact metadata off. Queue two consecutive tracks and check the next track is queued before the boundary. Verify pause, seek, resume, track change and artwork refresh. Confirm timing and audible transitions separately.

For DSP, check an identity filter first, then compare room filters at matched levels. Verify channel assignment, headroom and matching filters for every input rate you use. Start at low volume. Avoid stacking processing in the player and proxy. Stop playback immediately if unexpected noise occurs.

## Rollback and recovery

Select the direct renderer again in each controller, start a fresh queue and confirm the Frame follows it. Stop the proxy with `systemctl --user stop convostreamer.service`. Remove the optional unit and run `systemctl --user daemon-reload` if retiring it. Remove any temporary network allowances. Restore saved settings only with the service stopped.

The Python helper `convostreamer.recovery.inventory(root, original_filters, config, unit)` takes four absolute pathlib paths and returns a map of archive names to local files. It includes the private trial payload, settings, deployed banks, original WAVs, launch files and unit. Use only with a private backup destination and appropriate licensing. It does not transfer files. Preserve the interrupted snapshots separately if needed. Back up controller preferences separately too. Verify a restore in fresh staging, recreate empty filter directories and recheck dependencies, permissions, identities and expiry before starting. Keep the restored service stopped until deliberately selected.

From the repository root, run `python -m unittest test_convostreamer` for the synthetic checks. These tests do not exercise the vendor binary or confirm sound quality on your equipment.

## Optional renderer name

[streamer-name.patch](streamer-name.patch) targets the ConvoProxy build 1072 Go source. It changes the UPnP renderer label only. The media server name, renderer UUID and transport URLs stay unchanged. The source excerpts are covered by the [ConvoProxy MIT license](ConvoProxy-LICENSE).

In a disposable copy of the matching vendor source with its Go dependencies available, apply the patch and run the synthetic tests. Use Go 1.24 or later for the test directory helper. The tested compiler was Go 1.27.4.

```sh
patch -p1 < /path/to/streamer-name.patch
go test -vet=off -run '^TestStreamerFriendlyName$' .
go build -o convoproxy-custom .
```

Back up the executable, settings and service configuration before deploying. With the service stopped, set a single line in `var/settings.txt`, for example `ConvoProxy_StreamerName = Studio`. Set the readiness check's `STREAMER_NAME` to the same label and update the executable path and checksum pin for the reviewed build. Restart and refresh the controller's output list.

An absent or blank setting preserves `ConvoStreamer-<hostname>`. To revert the label, remove the setting and restore the expected default in the readiness check before restarting. For a full rollback restore the original executable, settings and service configuration together. Recheck compatibility before applying this patch to another release.

## Persistent DSPBridge

The [user unit template](dspbridge.service.in) runs the optional renderer continuously in bypass. It uses the same settings guard and readiness check as the trial. It has no expiry timer. Use only with a deployment authorized for continuous use. Keep the trial unit stopped and disabled.

1. Place this checkout at `~/frame-art` or adapt both helper paths. Install the vendor build privately on a mounted data volume. Keep its sibling `rollback24` directory for interrupted settings. Back up settings and filters independently.
2. Copy the template outside the repository as `~/.config/systemd/user/dspbridge.service`. Substitute all markers manually. Use simple paths without whitespace or shell metacharacters. `@MOUNT@` is the mount point relative to home and `@APP@` is the application directory relative to that mount. Supply its filesystem UUID, the reviewed executable SHA-256, the access-control system unit name and both full UPnP identifiers including the `uuid:` prefix. The access unit must restrict management to localhost and media delivery to trusted devices.
3. Match `STREAMER_NAME` to the actual renderer name. For DSPBridge use the optional patch above. The separate media server alias can be set in the controller. Keep the original library as the source to avoid duplicate catalogs.
4. Verify the unit with `systemd-analyze --user verify`, reload the user manager and start the service. Check that the direct renderer and DSPBridge are both discoverable. Verify a track at the downstream renderer before enabling startup with `systemctl --user enable dspbridge`. Confirm the data mount and user manager are available after boot.
5. To retire, select the direct renderer, then run `systemctl --user disable --now dspbridge`. Preserve the private settings and original executable for recovery.
