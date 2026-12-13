//! Consume already bounded UPnP elements. No XML parser, network or persistent state.
use pyo3::prelude::*;
use pyo3::types::PyDict;
use sha2::{Digest, Sha256};
use std::collections::{HashMap, HashSet};

fn alphanumeric(value: &str) -> bool {
    !value.is_empty() && value.bytes().all(|b| b.is_ascii_alphanumeric())
}

fn album_id<'a>(parent: &'a str, object: &'a str) -> Option<&'a str> {
    if let Some(id) = parent
        .strip_prefix("qobuz/album/")
        .filter(|s| alphanumeric(s))
    {
        return Some(id);
    }
    let mut parts = object.strip_prefix("qobuz/")?.rsplit('/');
    let track = parts.next()?;
    let album = parts.next()?;
    if parts.next()? != "albums"
        || !alphanumeric(album)
        || track.is_empty()
        || !track.bytes().all(|b| b.is_ascii_digit())
    {
        return None;
    }
    parts
        .all(|part| {
            !part.is_empty()
                && part
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
        })
        .then_some(album)
}

fn fingerprint(uri: &str) -> String {
    if uri.is_empty() {
        return "missing".into();
    }
    let digest = Sha256::digest(uri.as_bytes());
    format!("{digest:x}")[..12].to_owned()
}

fn credit(role: &str) -> Option<&'static str> {
    match role.to_lowercase().as_str() {
        "" => Some("artist"),
        "albumartist" => Some("albumArtist"),
        "composer" => Some("composer"),
        "conductor" => Some("conductor"),
        "orchestra" => Some("orchestra"),
        "performer" => Some("performer"),
        "soloist" => Some("soloist"),
        _ => None,
    }
}

fn annotation(text: &str) -> Option<(&'static str, &str)> {
    let (name, value) = text.strip_prefix("tag.")?.split_once('=')?;
    let key = match name.to_lowercase().as_str() {
        "work" => "work",
        "group" => "group",
        "movement" => "movement",
        "movementname" => "movementName",
        "movementnumber" => "movementNumber",
        _ => return None,
    };
    Some((key, value))
}

#[derive(Default)]
struct CreditList {
    display: String,
    seen: HashSet<String>,
}

impl CreditList {
    fn add(&mut self, text: &str) {
        // Preserve the reference decoder's semicolon-delimited membership rules.
        if self.seen.contains(text) {
            return;
        }
        self.seen.extend(text.split("; ").map(str::to_owned));
        if !self.display.is_empty() {
            self.display.push_str("; ");
        }
        self.display.push_str(text);
    }
}

fn attr(element: &Bound<'_, PyAny>, name: &str) -> PyResult<String> {
    element.call_method1("get", (name, ""))?.extract()
}

type Observation<'py> = (Bound<'py, PyDict>, String, String);

#[pyfunction]
fn observe<'py>(
    py: Python<'py>,
    root: &Bound<'py, PyAny>,
    track_uri: &str,
    seconds: &Bound<'py, PyAny>,
) -> PyResult<Observation<'py>> {
    let fields = PyDict::new(py);
    let mut credits: HashMap<&str, CreditList> = HashMap::new();
    let mut resource = String::new();
    if !root.is_none() {
        for element in root.call_method0("iter")?.try_iter()? {
            let element = element?;
            let tag: String = element.getattr("tag")?.extract()?;
            let name = tag.rsplit('}').next().unwrap_or_default();
            if name == "item" {
                let id = attr(&element, "id")?;
                fields.set_item("object_id", &id)?;
                if let Some(album) = album_id(&attr(&element, "parentID")?, &id) {
                    fields.set_item("album_id", album)?;
                }
                continue;
            }
            let Some(text) = element.getattr("text")?.extract::<Option<String>>()? else {
                continue;
            };
            if text.is_empty() {
                continue;
            }
            match name {
                "albumArtURI" | "album" | "title" | "genre" | "date" => {
                    fields.set_item(name, text)?
                }
                "artist" | "author" => {
                    if let Some(key) = credit(&attr(&element, "role")?) {
                        credits.entry(key).or_default().add(&text);
                    }
                }
                "userAnnotation" => {
                    if let Some((key, value)) = annotation(&text) {
                        fields.set_item(key, value)?;
                    }
                }
                "res" => {
                    resource = text;
                    fields.set_item("resource", &resource)?;
                    let length = seconds.call1((attr(&element, "duration")?,))?;
                    if !length.is_none() {
                        fields.set_item("duration_seconds", length)?;
                    }
                }
                _ => {}
            }
        }
    }
    for (key, names) in credits {
        fields.set_item(key, names.display)?;
    }
    let uri = if track_uri.is_empty() {
        resource
    } else {
        track_uri.to_owned()
    };
    let hash = fingerprint(&uri);
    Ok((fields, uri, hash))
}

#[pymodule]
fn frame_observer(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("API_VERSION", 1)?;
    m.add_function(wrap_pyfunction!(observe, m)?)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn identity_is_scoped_to_qobuz() {
        assert_eq!(
            album_id("qobuz/album/preferred", "qobuz/albums/abc/1"),
            Some("preferred")
        );
        assert_eq!(album_id("", "qobuz/a-b/c_d/albums/abc/1"), Some("abc"));
        for bad in [
            "qobuz//albums/a/1",
            "qobuz/../albums/a/1",
            "qobuz/albums/a/١",
            "qobuz/albums/a/1/extra",
            "https://example.org/albums/a/1",
        ] {
            assert_eq!(album_id("", bad), None);
        }
    }
    #[test]
    fn movement_and_credits() {
        assert_eq!(
            annotation("tag.MovementName=I=A"),
            Some(("movementName", "I=A"))
        );
        assert_eq!(annotation("tag.Arbitrary=1"), None);
        assert_eq!(credit("AlbumArtist"), Some("albumArtist"));
        assert_eq!(credit("Producer"), None);
    }
    #[test]
    fn stable_short_fingerprints() {
        assert_eq!(fingerprint(""), "missing");
        assert_eq!(fingerprint("abc"), "ba7816bf8f01");
    }
}
