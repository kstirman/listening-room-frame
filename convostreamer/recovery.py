"""Identify trial inputs for an existing private backup job. No upload."""
from pathlib import Path
from .trial import regular


def inventory(root, original_filters, config, unit):
    """Return logical restore names mapped to private local paths."""
    result = {}

    def add(key, path):
        result[key] = regular(path)

    def walk(folder, prefix, skip=()):
        if folder.resolve(strict=True) != folder or not folder.is_dir():
            raise ValueError("Invalid recovery directory")
        for path in sorted(folder.iterdir()):
            if path.name in skip or path.name.startswith("._"):
                continue
            if path.is_symlink() or path.stat().st_dev != folder.stat().st_dev:
                raise ValueError("Unexpected recovery input")
            if path.is_dir():
                walk(path, prefix / path.name)
            elif path.is_relative_to(original_filters) and path.suffix.lower() != ".wav":
                continue
            else:
                add(prefix / path.name, path)

    app = root / "ConvoProxy-3"
    prefix = Path("trial/ConvoProxy-3")
    regular(app / "convoproxy")
    walk(app, prefix, ("var", "playhrt-diag.txt"))
    var = app / "var"
    for bank in ("filters", "loco-filters"):
        walk(var / bank, prefix / "var" / bank)
    for path in [var / "settings.txt", *var.glob("streamer_prefs-*.txt")]:
        add(prefix / "var" / path.name, path)
    add(Path("trial/rollback24/settings.txt"), root / "rollback24/settings.txt")
    walk(original_filters, Path("originals"))
    for name in ("trial.py", "ready.py", "trial.env"):
        add(Path("config") / name, config / name)
    add(Path("unit/convostreamer.service"), unit)
    return result
