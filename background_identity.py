"""Edition keys for cached backgrounds. A cache key alone never authorizes a purchase."""
import re
from urllib.parse import unquote, urlsplit

from auto_catalog import artwork_edition

EMPTY = ('', (), None)
ESCAPE = re.compile(r'[%*]([0-9A-Fa-f]{2})')


def resolve(metadata, details, canonical, *, local_resource=None):
    """Return primary key, historical variants and the exact local favorites URI.

    Only pass local_resource from a unique internal library match. Never use
    the directory of a proxy URL or an album name as a release identifier.
    """
    if metadata.get('source') not in (None, 'upnp'):
        return EMPTY
    album_id = metadata.get('album_id')
    cover_id = artwork_edition(metadata.get('albumArtURI'))
    if album_id or cover_id:
        aid = album_id or cover_id
        if (local_resource is not None or not isinstance(aid, str)
                or not re.fullmatch('[A-Za-z0-9]{1,64}', aid) or (cover_id and cover_id != aid)):
            return EMPTY
        return 'qobuz:' + aid, (), None

    uri = local_resource if local_resource is not None else metadata.get('resource')
    url = local_url(uri)
    if url is None:
        return EMPTY

    # MinimServer uses *XX escapes while library matches use %XX. Choose
    # the same primary key across transports and retain legacy spellings.
    directory = url.path.rsplit('/', 1)[0]
    star = ESCAPE.sub(lambda m: '*' + m[1].upper(), directory)
    percent = ESCAPE.sub(lambda m: '%' + m[1].upper(), directory)
    names = (details.get('display_album'), metadata.get('album'))
    keys = tuple(dict.fromkeys(
        canonical('local:' + path + ':' + name)
        for name in names if isinstance(name, str) and name.strip()
        for path in (star, percent, directory)))
    return (keys[0], keys[1:], uri) if keys else EMPTY


def local_url(uri):
    """Validate MinimServer syntax without treating it as proof of a file or origin."""
    if not isinstance(uri, str) or not uri or not uri.isprintable():
        return None
    try:
        url = urlsplit(uri)
        if (url.scheme not in ('http', 'https') or not url.hostname or url.port == 0
                or url.username is not None or url.query or url.fragment
                or not url.path.startswith('/minimserver/')):
            return None
    except ValueError:
        return None
    parts = url.path.split('/')[2:]
    if len(parts) < 2:
        return None
    for part in parts:
        decoded = unquote(ESCAPE.sub(r'%\1', part))
        if decoded in ('', '.', '..') or '/' in decoded or '\\' in decoded or not decoded.isprintable():
            return None
    return url
