"""Create a deterministic, source-only update for an unbooted Noble stage."""
import argparse
import hashlib
import json
from pathlib import Path
import deploy


def bundle(directory):
    result = {}
    for name in (*deploy.UPDATE, "migrate-home.py"):
        path = directory / name
        if path.resolve() != path or not path.is_file():
            raise ValueError("Unexpected source " + name)
        result[name] = path.read_text(encoding="utf8")
    return (json.dumps(result, sort_keys=True, separators=(",", ":"))+"\n").encode("ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    path = parser.parse_args().output
    raw = bundle(Path(__file__).resolve().parent)
    with path.open("xb") as stream:
        stream.write(raw)
    print(hashlib.sha256(raw).hexdigest(), path.name)
