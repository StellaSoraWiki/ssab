#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Capture or build a deterministic Microsoft Learn style guide snapshot."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

ROOT = "https://learn.microsoft.com/en-us/style-guide/"
TOC_URL = ROOT + "toc.json"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pages_from_toc(toc: dict) -> list[dict[str, str]]:
    pages = []

    def visit(items: list[dict], parents: list[str]) -> None:
        for item in items:
            title = item.get("toc_title", "")
            trail = parents + ([title] if title else [])
            href = item.get("href")
            if href:
                url = urljoin(ROOT, href)
                slug = url.removeprefix(ROOT).strip("/") or "welcome"
                parts = slug.split("/")
                if item.get("children"):
                    path = "pages/" + "/".join(parts + [parts[-1] + ".md"])
                else:
                    path = "pages/" + "/".join(parts[:-1] + [parts[-1] + ".md"])
                pages.append({"title": title, "url": url, "path": path,
                              "hierarchy": " / ".join(trail)})
            visit(item.get("children", []), trail)

    visit(toc.get("items", []), [])
    paths = [page["path"] for page in pages]
    if len(paths) != len(set(paths)):
        raise ValueError("TOC generated duplicate output paths")
    return pages


def request(url: str, retries: int = 5) -> bytes:
    last_error = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "microsoft-writing-style-snapshot/1.0"})
            with urllib.request.urlopen(req, timeout=45) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code == 429 and attempt + 1 < retries:
                delay = error.headers.get("Retry-After")
                time.sleep(float(delay) if delay and delay.isdigit() else min(15 * (attempt + 1), 60))
            elif attempt + 1 < retries:
                time.sleep(min(2 ** attempt, 12))
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
            if attempt + 1 < retries:
                time.sleep(min(2 ** attempt, 12))
    raise RuntimeError(f"Unable to fetch {url}: {last_error}")


def stable_json(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def source_date(body: bytes) -> str | None:
    text = body[:4096].decode("utf-8", errors="replace")
    match = re.search(r"(?m)^ms\.date:\s*['\"]?([^\s'\"]+)", text)
    return match.group(1).split("T", 1)[0] if match else None


def url_key(url: str) -> str:
    parts = urlsplit(url)
    path = unquote(parts.path).rstrip("/")
    if path.endswith(".md"):
        path = path[:-3]
    return parts.netloc.casefold(), path.casefold()


def rewrite_links(body: bytes, entry: dict, by_key: dict) -> bytes:
    text = body.decode("utf-8", errors="replace")
    link_start = re.compile(r"!?\[[^\]]*\]\(")
    fence = None

    def rewrite_line(line: str) -> str:
        output = []
        cursor = 0
        for match in link_start.finditer(line):
            start = match.end()
            if start <= cursor:
                continue
            target_start = start
            if target_start < len(line) and line[target_start] == "<":
                angle_end = line.find(">", target_start + 1)
                if angle_end < 0:
                    continue
                target_end = angle_end + 1
                raw = line[target_start + 1:angle_end]
            else:
                target_end = target_start
                depth = 0
                while target_end < len(line):
                    char = line[target_end]
                    if char == "(":
                        depth += 1
                    elif char == ")":
                        if depth == 0:
                            break
                        depth -= 1
                    elif char.isspace():
                        break
                    target_end += 1
                raw = line[target_start:target_end]
            close = target_end
            parens = 0
            while close < len(line):
                if line[close] == "(":
                    parens += 1
                elif line[close] == ")":
                    if parens == 0:
                        break
                    parens -= 1
                close += 1
            if close >= len(line):
                continue
            target = raw
            if not target or target.startswith(("#", "mailto:", "tel:", "data:")):
                continue
            resolved = urljoin(entry["url"], target)
            parts = urlsplit(resolved)
            if parts.scheme not in ("http", "https"):
                continue
            found = by_key.get(url_key(resolved))
            if not found:
                # Keep external links untouched; make unlisted relative Learn links portable
                if parts.netloc.casefold() == "learn.microsoft.com":
                    resolved = urldefrag(resolved)[0]
                    if parts.fragment:
                        resolved += "#" + parts.fragment
                    replacement = resolved
                else:
                    continue
            else:
                fragment = ("#" + parts.fragment) if parts.fragment else ""
                if found["url"] == entry["url"] and fragment:
                    replacement = fragment
                else:
                    source_path = Path(entry["path"])
                    target_path = Path(found["path"])
                    replacement = os.path.relpath(target_path, source_path.parent)
                    replacement = replacement.replace(os.sep, "/") + fragment
            output.append(line[cursor:target_start])
            output.append(replacement)
            cursor = target_end
        output.append(line[cursor:])
        return "".join(output)

    output = []
    for line in text.splitlines(keepends=True):
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        if marker:
            token = marker.group(1)[0]
            if fence is None:
                fence = token
            elif fence == token:
                fence = None
            output.append(line)
            continue
        if fence:
            output.append(line)
            continue
        # Protect inline code spans while rewriting Markdown links elsewhere
        chunks = re.split(r"(`+[^`]*`+)", line)
        output.append("".join(chunk if chunk.startswith("`") else rewrite_line(chunk)
                              for chunk in chunks))
    return "".join(output).encode("utf-8")


def atomic_install(staging: Path, destination: Path) -> None:
    backup = destination.with_name(destination.name + ".previous")
    if backup.exists():
        shutil.rmtree(backup)
    if destination.exists():
        destination.rename(backup)
    try:
        staging.rename(destination)
    except Exception:
        if backup.exists():
            backup.rename(destination)
        raise
    if backup.exists():
        shutil.rmtree(backup)


def normalize_title(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).casefold()
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", value)


def pdf_pages(pdf_file: Path, entries: list[dict[str, str]]) -> dict[str, tuple[bytes, dict]]:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_file))
    pdf_date = reader.metadata.creation_date.strftime("%Y-%m-%d") if reader.metadata and reader.metadata.creation_date else None
    outline = []

    def flatten(items: list) -> None:
        for item in items:
            if isinstance(item, list):
                flatten(item)
            else:
                try:
                    number = reader.get_destination_page_number(item)
                    if number is not None and number >= 0:
                        outline.append((item.title, number))
                except (TypeError, ValueError):
                    continue

    flatten(reader.outline)
    starts: dict[int, str] = {}
    for title, number in outline:
        starts.setdefault(number, title)
    ordered = sorted(starts.items())
    if len(ordered) != len(entries):
        raise ValueError(f"PDF has {len(ordered)} article starts; TOC has {len(entries)}")
    result = {}
    for index, ((start, outline_title), entry) in enumerate(zip(ordered, entries)):
        if normalize_title(outline_title) != normalize_title(entry["title"]):
            raise ValueError(f"PDF outline/TOC mismatch at {index}: {outline_title!r} != {entry['title']!r}")
        end = ordered[index + 1][0] if index + 1 < len(ordered) else len(reader.pages)
        text = "\n\n".join((reader.pages[n].extract_text() or "").strip()
                           for n in range(start, end)).strip()
        if not text:
            raise ValueError(f"PDF article extracted no text: {entry['title']}")
        # The PDF is paginated reference text, so retain its readable text extraction
        body = ("<!-- Source: official Microsoft Learn PDF; pages "
                f"{start + 1}-{end}; PDF metadata date {pdf_date or 'unknown'} -->\n\n{text}\n").encode()
        date_match = re.search(r"Article\s*[•·]\s*(\d{1,2}/\d{1,2}/\d{4})", text[:500])
        result[entry["url"]] = (body, {"format": "pdf-text", "pdf_pages": [start + 1, end],
                                       "last_updated": date_match.group(1) if date_match else pdf_date})
    return result


def snapshot(toc_bytes: bytes, fetched: dict[str, bytes], destination: Path,
             pdf_file: Path | None = None) -> None:
    toc = json.loads(toc_bytes)
    entries = pages_from_toc(toc)
    by_url = {entry["url"]: entry for entry in entries}
    if len(by_url) != len(entries):
        raise ValueError("TOC has duplicate article URLs")
    fallback = pdf_pages(pdf_file, entries) if pdf_file else {}
    if set(fetched) | set(fallback) != set(by_url):
        missing = sorted(set(by_url) - set(fetched))
        extra = sorted(set(fetched) - set(by_url))
        raise ValueError(f"Input coverage mismatch; missing={len(missing)} extra={len(extra)}")
    by_key = {url_key(url): entry for url, entry in by_url.items()}

    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=destination.name + ".tmp-", dir=destination.parent))
    try:
        manifest = []
        for entry in entries:
            body = fetched.get(entry["url"])
            if body is None:
                body, meta = fallback[entry["url"]]
            else:
                meta = {"format": "learn-markdown", "last_updated": source_date(body)}
            if not body.strip():
                raise ValueError(f"Empty page: {entry['url']}")
            if meta["format"] == "learn-markdown":
                body = rewrite_links(body, entry, by_key)
            relative = Path(entry["path"])
            target = staging / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
            manifest.append({**entry, **meta, "sha256": digest(body)})
        (staging / "toc.json").write_bytes(toc_bytes)
        (staging / "manifest.json").write_bytes(stable_json({
            "source": TOC_URL,
            "articles": manifest,
        }))
        atomic_install(staging, destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def capture(destination: Path, workers: int, archive: Path | None = None,
            pdf_file: Path | None = None) -> None:
    toc_bytes = request(TOC_URL)
    entries = pages_from_toc(json.loads(toc_bytes))
    fetched: dict[str, bytes] = {}
    response_dir = archive / "responses" if archive else None
    if archive:
        archive.mkdir(parents=True, exist_ok=True)
        (archive / "toc.json").write_bytes(toc_bytes)
        response_dir.mkdir(parents=True, exist_ok=True)
        for entry in entries:
            cached = response_dir / (digest(entry["url"].encode()) + ".md")
            if cached.is_file() and cached.stat().st_size:
                fetched[entry["url"]] = cached.read_bytes()
    errors: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(request, e["url"] + "?accept=text/markdown"): e
                      for e in entries if e["url"] not in fetched}
        for future in concurrent.futures.as_completed(future_map):
            entry = future_map[future]
            try:
                data = future.result()
                if not data.strip():
                    raise RuntimeError("empty response")
                fetched[entry["url"]] = data
                if response_dir:
                    (response_dir / (digest(entry["url"].encode()) + ".md")).write_bytes(data)
            except Exception as error:
                errors.append(f"{entry['url']}: {error}")
    if errors and not pdf_file:
        raise RuntimeError(f"Capture incomplete ({len(errors)} failed):\n" + "\n".join(errors[:20]))
    snapshot(toc_bytes, fetched, destination, pdf_file)


def build(input_dir: Path, destination: Path, pdf_file: Path | None = None) -> None:
    toc_bytes = (input_dir / "toc.json").read_bytes()
    entries = pages_from_toc(json.loads(toc_bytes))
    fetched = {}
    for entry in entries:
        filename = input_dir / "responses" / (digest(entry["url"].encode()) + ".md")
        if filename.is_file():
            fetched[entry["url"]] = filename.read_bytes()
        elif not pdf_file:
            raise ValueError(f"Captured response missing: {filename}")
    snapshot(toc_bytes, fetched, destination, pdf_file)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    online = sub.add_parser("refresh", help="fetch official Learn content and install a snapshot")
    online.add_argument("--output", type=Path, required=True)
    online.add_argument("--archive", type=Path, help="save raw TOC and page responses for offline builds")
    online.add_argument("--workers", type=int, default=4)
    online.add_argument("--pdf-fallback", type=Path, help="official Learn PDF to fill missing Markdown pages")
    offline = sub.add_parser("build", help="build from a captured input bundle")
    offline.add_argument("--input", type=Path, required=True)
    offline.add_argument("--output", type=Path, required=True)
    offline.add_argument("--pdf-fallback", type=Path, help="official Learn PDF to fill missing archived responses")
    args = parser.parse_args()
    try:
        if args.command == "refresh":
            if not 1 <= args.workers <= 32:
                parser.error("--workers must be between 1 and 32")
            capture(args.output, args.workers, args.archive, args.pdf_fallback)
        else:
            build(args.input, args.output, args.pdf_fallback)
    except Exception as error:
        print(f"refresh failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
