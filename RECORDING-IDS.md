# Recording IDs

The Frame assigns a private random 128-bit key to a track within its edition.
Preserve the full music catalog database in backups. The keys live in that
database and a fresh catalog generates different keys. No player plug-in, tag
rewrite, network identity service or desktop process is required.

## Intake and playback

On first startup, the bridge indexes existing edition rows, local files and
saved JPLAY tracks in one transaction. SQLite triggers index new catalog inserts
and updates in the same transaction as the importer, including external writers.
A failed import rolls its IDs back too. A new file becomes eligible when the
library scan indexes it. A first encounter with an explicit Qobuz album and
track can also reserve an ID before a complete listing arrives.

The library scan caches audio checksums in `metadata_audio_paths`. For FLAC
with a nonzero STREAMINFO checksum it uses the embedded PCM checksum and
sample format. It trusts the encoder's checksum and does not verify the stream.
Other supported files use FFprobe and FFmpeg to hash the first decoded audio
stream as signed 32-bit PCM with SHA-256, including sample rate and channel
count in the lookup key. Install both tools for this fallback. These formats
are separate namespaces. Transcoding or changing decoder behavior may affect
a match. Checksums are evidence of audio identity, not file integrity receipts.

A rescan after a tag edit or a move within one library can recover the original
ID from the audio. A new copy alongside an existing one keeps a separate ID.
For duplicates, prefer the same path or an unambiguous filesystem rename.
Without sufficient evidence retain separate records. Explicitly conflicting
edition IDs cannot be joined by audio. Keep verified intake receipts and
publication controls in place. A failed decode, missing file or pending
identity check does not authorize a new content link. The existing local
locator remains available for indexed files without a checksum. A file with
a changed checksum may have to wait for the next background library scan.

A provider track is scoped to the exact release. An ordinal can be linked to
a provider track when a verified single-disc edition and independently saved
JPLAY listing agree on position, title, version and duration. The first key
survives either import order. A track ID without its parent requires a unique
edition. A controller that hides IDs can still supply a source path or
unambiguous metadata. A cover alone or an unqualified numeric player ID is
insufficient. A replacement release has its own identity pending verification.

The resolver reads current reviewed fields and grouping on lookup. It does
not copy captions into the identity tables. The private ID stays out of TV
captions, provider requests and playback logs. Listening history keeps its
existing keys. Display matching confers no extra permission to purchase artwork.

## Maintenance

Back up the catalog before upgrading. The registry uses
`metadata_recording_ids` and `metadata_recording_links`. Do not remove these
tables or their triggers during catalog cleanup. Restoring an older application
can leave the additive registry in place. For an offline check run
`python3 -B -m unittest test_recording_ids` with project dependencies installed.
