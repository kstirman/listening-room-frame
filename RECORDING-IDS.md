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

A verified local intake receipt supplies the edition and file checksum. This
supports a move inside the same library when the verified receipt follows the
file. Legacy files use their resolved path, size and modification time. A move,
replacement or retag of a legacy file can create a different ID. The Frame
checks current file details before returning a saved recording. Two identical
metadata matches cannot select a file without more evidence.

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
