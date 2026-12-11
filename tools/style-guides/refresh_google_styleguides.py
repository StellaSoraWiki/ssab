#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Refresh pinned Google style-guide references and render offline skill copies."""

import argparse
import hashlib
import io
import json
import re
import tarfile
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath

REPOSITORY = "google/styleguide"
REVISION_PATTERN = re.compile(r"[0-9a-f]{40}")
LICENSE = "Creative Commons Attribution 3.0 Unported (CC BY 3.0)"
API_ROOT = "https://api.github.com/repos/" + REPOSITORY
ARCHIVE_ROOT = "https://codeload.github.com/" + REPOSITORY + "/tar.gz/"
ROOT = Path(__file__).resolve().parents[2]
LOCK_PATH = ROOT / "tools/style-guides/google-styleguide.lock.json"
SOURCE_ROOT = ROOT / "tools/style-guides/sources"
FILES = (
    "go/index.md",
    "go/guide.md",
    "go/decisions.md",
    "go/best-practices.md",
    "docguide/README.md",
    "docguide/READMEs.md",
    "docguide/best_practices.md",
    "docguide/philosophy.md",
    "docguide/style.md",
    "pyguide.md",
    "LICENSE",
)
OUTPUTS = {
    "go": (
        "go/index.md",
        "go/guide.md",
        "go/decisions.md",
        "go/best-practices.md",
        "LICENSE",
    ),
    "markdown": (
        "docguide/README.md",
        "docguide/READMEs.md",
        "docguide/best_practices.md",
        "docguide/philosophy.md",
        "docguide/style.md",
        "LICENSE",
    ),
    "python": ("pyguide.md", "LICENSE"),
}


def sha256(data):
    """Return the SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def request_json(url):
    """Fetch JSON from GitHub's public API."""
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "repository-style-guide-refresh",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def commit_metadata(revision):
    """Return authoritative SHA and commit date for a GitHub revision."""
    commit = request_json(f"{API_ROOT}/commits/{revision}")
    actual_revision = commit.get("sha", "")
    if not REVISION_PATTERN.fullmatch(actual_revision):
        raise RuntimeError("GitHub returned an invalid commit SHA")
    if revision != "gh-pages" and actual_revision != revision:
        raise RuntimeError("GitHub resolved a different commit than requested")
    date = commit.get("commit", {}).get("author", {}).get("date", "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", date):
        raise RuntimeError("GitHub returned an invalid commit date")
    return actual_revision, date[:10]


def archive_sources(revision):
    """Fetch and fully validate the pinned source archive in memory."""
    url = ARCHIVE_ROOT + revision
    request = urllib.request.Request(
        url, headers={"User-Agent": "repository-style-guide-refresh"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        archive = response.read()

    root_name = f"styleguide-{revision}"
    extracted = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar.getmembers():
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or not path.parts:
                raise RuntimeError(f"Unsafe path in source archive: {member.name}")
            if path.parts[0] != root_name:
                raise RuntimeError("Archive contains an unexpected root directory")
            relative = PurePosixPath(*path.parts[1:]).as_posix()
            if not relative:
                if not member.isdir():
                    raise RuntimeError("Archive root is not a directory")
                continue
            if member.isdir():
                continue
            if not member.isfile():
                raise RuntimeError(f"Unexpected non-file archive member: {member.name}")
            stream = tar.extractfile(member)
            if stream is None:
                raise RuntimeError(f"Cannot read source archive member: {member.name}")
            data = stream.read()
            if len(data) != member.size:
                raise RuntimeError(f"Truncated source archive member: {member.name}")
            if relative not in FILES:
                continue
            if relative in extracted:
                raise RuntimeError(f"Duplicate path in source archive: {relative}")
            extracted[relative] = data
    missing = sorted(set(FILES) - extracted.keys())
    if missing:
        raise RuntimeError("Source archive is missing: " + ", ".join(missing))
    if b"Attribution 3.0 Unported" not in extracted["LICENSE"]:
        raise RuntimeError("Source archive has an unexpected license")
    return extracted


def canonical_lock(revision, date, sources):
    """Build deterministic lock data from verified source bytes."""
    return {
        "repository": REPOSITORY,
        "revision": revision,
        "commit_date": date,
        "license": LICENSE,
        "sha256": {name: sha256(sources[name]) for name in FILES},
    }


def read_lock():
    """Load and validate the checked-in source lock and its local snapshot."""
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    revision = lock.get("revision", "")
    if not REVISION_PATTERN.fullmatch(revision):
        raise RuntimeError("Source lock contains an invalid revision")
    if lock.get("repository") != REPOSITORY or lock.get("license") != LICENSE:
        raise RuntimeError("Source lock repository or license is unexpected")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", lock.get("commit_date", "")):
        raise RuntimeError("Source lock contains an invalid commit date")
    if set(lock.get("sha256", {})) != set(FILES):
        raise RuntimeError("Source lock has an incomplete file manifest")
    sources = {}
    for name in FILES:
        path = SOURCE_ROOT / revision / name
        data = path.read_bytes()
        if sha256(data) != lock["sha256"][name]:
            raise RuntimeError(f"Pinned source does not match lock: {name}")
        sources[name] = data
    return lock, sources


def write_lock(data):
    """Atomically replace the checked-in JSON lock."""
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=LOCK_PATH.parent, delete=False
    ) as temporary:
        temporary.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        temporary_path = Path(temporary.name)
    temporary_path.replace(LOCK_PATH)


def refresh_sources(revision):
    """Verify an archive, then add a locked immutable source snapshot."""
    actual_revision, date = commit_metadata(revision)
    sources = archive_sources(actual_revision)
    lock = canonical_lock(actual_revision, date, sources)
    current = None
    if LOCK_PATH.exists():
        current, _ = read_lock()
    if current == lock:
        return current, [], False

    snapshot = SOURCE_ROOT / actual_revision
    if snapshot.exists():
        existing = {name: (snapshot / name).read_bytes() for name in FILES}
        if canonical_lock(actual_revision, date, existing) != lock:
            raise RuntimeError("Existing snapshot conflicts with verified archive")
    else:
        with tempfile.TemporaryDirectory(
            dir=SOURCE_ROOT, prefix=f".{actual_revision}."
        ) as temporary:
            temporary_root = Path(temporary)
            for name, data in sources.items():
                target = temporary_root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            temporary_root.replace(snapshot)
    write_lock(lock)
    changes = []
    previous_hashes = current["sha256"] if current else {}
    for name in FILES:
        old = previous_hashes.get(name, "absent")
        new = lock["sha256"][name]
        if old != new:
            changes.append((name, old, new))
    return lock, changes, True


def render(lock, sources, check=False):
    """Render local source copies into the three skill reference folders."""
    changes = []
    revision = lock["revision"]
    date = lock["commit_date"]
    for skill, files in OUTPUTS.items():
        destination = (
            ROOT
            / ".agents/skills"
            / f"google-{skill}-style/references/google-styleguide"
        )
        for relative in files:
            data = sources[relative]
            target = destination / relative
            old = target.read_bytes() if target.exists() else None
            if old != data:
                if check:
                    raise RuntimeError(
                        "Generated reference is stale: "
                        f"{target.relative_to(ROOT)}"
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                changes.append(str(target.relative_to(ROOT)))
        source_note = (
            "# Source\n\n"
            "These offline references are copied verbatim from "
            "`google/styleguide` "
            f"revision `{revision}` (commit date {date}). The source files are "
            f"licensed under {lock['license']}. See `LICENSE` in this "
            "directory.\n"
        )
        note_path = destination / "SOURCE.md"
        old = note_path.read_text(encoding="utf-8") if note_path.exists() else None
        if old != source_note:
            if check:
                raise RuntimeError(
                    "Generated reference is stale: "
                    f"{note_path.relative_to(ROOT)}"
                )
            note_path.parent.mkdir(parents=True, exist_ok=True)
            note_path.write_text(source_note, encoding="utf-8")
            changes.append(str(note_path.relative_to(ROOT)))
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--refresh",
        action="store_true",
        help="fetch and verify a source archive before updating the lock",
    )
    mode.add_argument(
        "--check", action="store_true", help="verify offline copies match the lock"
    )
    mode.add_argument(
        "--build",
        action="store_true",
        help="render skill copies from the offline lock",
    )
    parser.add_argument(
        "--revision", metavar="SHA", help="full commit SHA to refresh"
    )
    parser.add_argument(
        "--latest",
        action="store_true",
        help="resolve the current google/styleguide gh-pages commit",
    )
    args = parser.parse_args()
    if args.revision and not args.refresh:
        parser.error("--revision requires --refresh")
    if args.latest and not args.refresh:
        parser.error("--latest requires --refresh")
    if args.revision and args.latest:
        parser.error("choose either --revision or --latest")
    if args.refresh and not (args.revision or args.latest):
        parser.error("--refresh requires --revision SHA or --latest")

    if args.refresh:
        requested = args.revision or "gh-pages"
        if args.revision and not REVISION_PATTERN.fullmatch(args.revision):
            parser.error("--revision must be a full 40-character lowercase SHA")
        lock, input_changes, lock_changed = refresh_sources(requested)
        print("Pinned inputs changed:" if input_changes else "Pinned inputs unchanged.")
        for name, old, new in input_changes:
            old_short = old[:12] if old != "absent" else old
            print(f"  {name}: {old_short} -> {new[:12]}")
        if lock_changed:
            print(f"Updated lock to {lock['revision']}.")
    else:
        lock, sources = read_lock()

    if args.refresh:
        lock, sources = read_lock()
    output_changes = render(lock, sources, check=args.check)
    if output_changes:
        print("Updated generated references:")
        for path in output_changes:
            print(f"  {path}")
    elif not args.refresh or not input_changes:
        print("Generated references unchanged.")
    print(f"Source revision: {lock['revision']} (commit date {lock['commit_date']})")
    print(f"License: {lock['license']}")
    if args.check:
        print("Generated references match the locked local inputs.")


if __name__ == "__main__":
    main()
