# SPDX-License-Identifier: CC0-1.0

"""Apply a plan to the wiki.

The publisher is the single wiki write path for the framework
pipelines. It resolves every edit summary by key from
edit-summaries.yaml and refuses to run when a key is missing, so
nothing is written with an invented summary. The collaborators
that read the wiki or download files are injected, which keeps
the write logic testable offline.
"""

import os
import time

from core.config import load_flags
from core.media import curl_cached
from core.wiki import live_text, login_wiki, wiki_client

_COMMON = load_flags("core/common")


class SummaryError(RuntimeError):
    """A required edit summary key has no summary."""

    def __init__(self, missing):
        self.missing = list(missing)
        super().__init__(
            "missing edit summaries: " + ", ".join(self.missing)
        )


class Publisher:
    """Write one Plan to the wiki, or print it without writing."""

    def __init__(
        self,
        summaries,
        required_keys=(),
        *,
        file_exists,
        apply_link_edit,
        page_text=None,
        download=None,
        verify_series=None,
        on_page_created=None,
        client=None,
        login=None,
        sleep=None,
        dry_run=False,
        on_exception=None,
        log=None,
    ):
        missing = [key for key in required_keys if key not in summaries]
        if missing:
            raise SummaryError(missing)
        self._summaries = dict(summaries)
        self._file_exists = file_exists
        self._apply_link_edit = apply_link_edit
        self._page_text = page_text if page_text is not None else live_text
        self._download = download if download is not None else curl_cached
        self._verify_series = verify_series
        self._on_page_created = on_page_created
        self._client = client if client is not None else wiki_client
        self._login = login if login is not None else login_wiki
        self._sleep = sleep if sleep is not None else time.sleep
        self._dry_run = dry_run
        self._on_exception = on_exception
        self._log = log if log is not None else print
        self._site = None
        self._client_module = None
        self._touched = []

    @property
    def touched(self):
        """Titles this publisher has written, in write order."""
        return list(self._touched)

    def _say(self, message):
        self._log(message)

    def _report(self, kind, detail):
        if self._on_exception is not None:
            self._on_exception(kind, detail)
        else:
            print(f"EXCEPTION {kind}: {detail}")

    def _ensure_site(self):
        """Log in once and return the (client module, site) pair."""
        if self._site is None:
            self._client_module = self._client()
            self._site = self._client_module.Site()
            self._login(self._site)
        return self._client_module, self._site

    @staticmethod
    def print_plan(plan):
        """Print a plan in full, writing nothing."""
        print(
            f"plan: {len(plan.uploads)} upload(s), "
            f"{len(plan.creates)} page(s) to create, "
            f"{len(plan.series_creates)} series page(s) to create, "
            f"{len(plan.link_edits)} link edit(s), "
            f"{len(plan.exceptions)} exception(s)"
        )
        for item in plan.creates:
            print(f"CREATE {item.title}")
        for item in plan.series_creates:
            print(f"CREATE SERIES {item.title}")
        for item in plan.uploads:
            print(f"UPLOAD {item.file} <- {item.image_url}")
        for item in plan.link_edits:
            print(f"EDIT {item.title}: {item.field} = [[{item.value}]]")
        for exception in plan.exceptions:
            print(f"EXCEPTION {exception}")
        for note in plan.notes:
            print(f"NOTE {note}")
        for item in plan.file_uploads:
            print(f"UPLOAD FILE {item.file} <- {item.source_url}")
        for item in plan.page_edits:
            print(f"EDIT PAGE {item.title}: {item.tag}")
        for item in plan.moves:
            print(f"MOVE {item.from_file} -> {item.to_file}")
        for item in plan.page_creates:
            print(f"CREATE PAGE {item.title}: {item.tag}")

    def apply(self, plan, post_links):
        """Apply a plan and return the counts of what was written.

        post_links maps the plan's source post IDs to their page
        URLs, used in the summary section of each uploaded file.
        """
        missing = [
            key for key in plan.summary_keys() if key not in self._summaries
        ]
        if missing:
            raise SummaryError(missing)
        client = self._client()
        site = client.Site()
        self._login(site)
        done = {
            "uploads": 0,
            "creates": 0,
            "series_creates": 0,
            "link_edits": 0,
        }
        for upload in plan.uploads:
            name = upload.file
            if self._file_exists(name):
                print(f"SKIP upload, file exists: {name}")
                continue
            path = self._download(upload.image_url, name)
            text = (
                "== Summary ==\n"
                f"Retrieved from {post_links[upload.en_post_id]}"
            )
            page = client.FilePage(site, name)
            page.upload(
                path,
                comment=self._summaries["banner_file_upload"],
                text=text,
                ignore_warnings=True,
            )
            done["uploads"] += 1
            print(f"UPLOADED {name}")
        for item in plan.creates:
            if self._page_text(item.title) is not None:
                print(f"SKIP create, page exists: {item.title}")
                continue
            page = client.Page(site, item.title)
            page.text = item.text
            page.save(summary=self._summaries["banner_page_create"])
            if self._on_page_created is not None:
                self._on_page_created(item)
            done["creates"] += 1
            print(f"CREATED {item.title}")
        for item in plan.series_creates:
            if self._page_text(item.title) is not None:
                print(f"SKIP series create, page exists: {item.title}")
                continue
            page = client.Page(site, item.title)
            page.text = item.text
            page.save(summary=self._summaries["banner_series_create"])
            done["series_creates"] += 1
            print(f"CREATED SERIES {item.title}")
            if self._verify_series is not None:
                if self._verify_series(item.title, item.runs):
                    print(
                        f"VERIFIED {item.title}: History lists "
                        f"{len(item.runs)} run(s)"
                    )
                else:
                    print(
                        f"REPORT {item.title}: History does not list "
                        "its runs yet"
                    )
        for edit in plan.link_edits:
            text = self._page_text(edit.title)
            if text is None:
                print(f"SKIP edit, page missing: {edit.title}")
                continue
            new_text = self._apply_link_edit(
                text, edit.field, edit.value, edit.mode
            )
            if new_text is None:
                print(
                    f"SKIP edit, nothing to change: {edit.title} "
                    f"{edit.field}"
                )
                continue
            page = client.Page(site, edit.title)
            page.text = new_text
            page.save(summary=self._summaries[edit.summary_key])
            done["link_edits"] += 1
            print(f"EDITED {edit.title}: {edit.field} = [[{edit.value}]]")
            self._sleep(1)
        print(
            f"apply: {done['uploads']} upload(s), "
            f"{done['creates']} page(s), "
            f"{done['series_creates']} series page(s), "
            f"{done['link_edits']} link edit(s)"
        )
        return done

    # ------------------------------------------------ posts plan items
    def apply_file_uploads(self, items):
        """Upload planned files; return {file name: status}.

        A file whose live page text already matches the plan is
        "already"; a file that exists with other text is a conflict
        and is not touched; a file that exists without its page
        text gets the text written under the item's exists summary
        key. In dry-run mode nothing is read or written and every
        item reports "dry-run". A missing summary stops only the
        item that needs it, reported through the exception sink.
        """
        statuses = {}
        for item in items:
            statuses[item.file] = self._apply_one_upload(item)
        return statuses

    def _apply_one_upload(self, item):
        name = item.file
        tag = f"upload {name}"
        if self._dry_run:
            self._say("DRY would " + tag)
            return "dry-run"
        live = self._page_text(_COMMON["file_prefix"] + name)
        if live == item.text:
            self._say("SKIP already-done " + tag)
            return "already"
        if live:
            self._report(
                "upload_conflict",
                f"{name} exists with unexpected text; not touching",
            )
            return "problem"
        if self._file_exists(name):
            return self._write_file_text(item)
        if item.summary_key not in self._summaries:
            self._report(
                "missing_summary",
                f"{item.summary_key} missing; upload of {name} stopped",
            )
            return "problem"
        try:
            path = self._download(item.source_url, name)
            if os.path.getsize(path) == 0:
                raise RuntimeError("empty download")
            client, site = self._ensure_site()
            page = client.FilePage(site, name)
            page.upload(
                path,
                comment=self._summaries[item.summary_key],
                text=item.text,
                ignore_warnings=True,
            )
            self._say("DONE " + tag)
            self._touched.append(_COMMON["file_prefix"] + name)
            return "uploaded"
        except Exception as ex:
            if "fileexists-no-change" in str(ex) and self._file_exists(name):
                self._say(
                    "NOTE "
                    + tag
                    + ": file content already present "
                    "(duplicate-completion race); writing page text"
                )
                return self._write_file_text(item)
            self._report("upload_failed", f"{name}: {ex!r}")
            return "problem"

    def _write_file_text(self, item):
        name = item.file
        tag = f"standardize {name}"
        if item.exists_summary_key not in self._summaries:
            self._report(
                "missing_summary",
                f"{item.exists_summary_key} missing; {tag} stopped",
            )
            return "problem"
        try:
            client, site = self._ensure_site()
            page = client.FilePage(site, name)
            page.text = item.text
            page.save(summary=self._summaries[item.exists_summary_key])
            self._say("DONE " + tag)
            self._touched.append(_COMMON["file_prefix"] + name)
            return "standardized"
        except Exception as ex:
            self._report("edit_failed", f"{tag}: {ex!r}")
            return "problem"

    def apply_page_edits(self, items):
        """Apply planned page edits; return one success flag per item.

        An edit applies only while the page still holds the item's
        base text; a page changed since planning aborts that edit.
        A missing summary stops the item even in dry-run mode.
        """
        return [self._apply_one_page_edit(item) for item in items]

    def _page_edit_summary(self, item):
        """The item's binned summary text, or None when unavailable.

        A binned summary with placeholders is a template: it renders
        only from the item's summary args, so an unfilled template
        stops the item like a missing summary does.
        """
        template = self._summaries.get(item.summary_key)
        if template is None:
            return None
        if "{" not in template:
            return template
        try:
            return template.format(**dict(item.summary_args))
        except (KeyError, IndexError, ValueError):
            return None

    def _apply_one_page_edit(self, item):
        summary = self._page_edit_summary(item)
        if summary is None:
            self._report(
                "missing_summary",
                f"{item.summary_key} missing or unfilled; "
                f"{item.tag} stopped",
            )
            return False
        if self._dry_run:
            self._say("DRY would edit page " + item.tag)
            return True
        try:
            client, site = self._ensure_site()
            page = client.Page(site, item.title)
            if page.text != item.base_text:
                self._report(
                    "page_changed",
                    f"{item.title} changed under the run; "
                    f"{item.tag} aborted",
                )
                return False
            page.text = item.text
            page.save(summary=summary)
            self._say("DONE page edit " + item.tag)
            self._touched.append(item.title)
            return True
        except Exception as ex:
            self._report("page_edit_failed", f"{item.tag}: {ex!r}")
            return False

    def apply_page_creates(self, items):
        """Create planned pages; return one success flag per item.

        Callers classify existence themselves, so an item is
        written as planned. A missing summary stops the item even
        in dry-run mode.
        """
        return [self._apply_one_create(item) for item in items]

    def _apply_one_create(self, item):
        if item.summary_key not in self._summaries:
            self._report(
                "missing_summary",
                f"{item.summary_key} missing; {item.tag} stopped",
            )
            return False
        if self._dry_run:
            self._say("DRY would create page " + item.tag)
            return True
        try:
            client, site = self._ensure_site()
            page = client.Page(site, item.title)
            page.text = item.text
            page.save(summary=self._summaries[item.summary_key])
            self._say("DONE create page " + item.tag)
            self._touched.append(item.title)
            return True
        except Exception as ex:
            self._report("create_failed", f"{item.tag}: {ex!r}")
            return False

    def apply_file_moves(self, items, pace_seconds=0.0):
        """Move planned files; return one status per item.

        A move whose source already redirects to the target is
        "already". In dry-run mode an item whose source exists and
        whose target does not is "would-move"; any other state is a
        problem, reported through the exception sink. Attempted
        moves after the first pause for pace_seconds, which keeps a
        caller under the wiki's move rate cap.
        """
        statuses = []
        attempts = 0
        for item in items:
            status, attempts = self._apply_one_move(
                item, pace_seconds, attempts
            )
            statuses.append(status)
        return statuses

    def _apply_one_move(self, item, pace_seconds, attempts):
        src_title = _COMMON["file_prefix"] + item.from_file
        dst_title = _COMMON["file_prefix"] + item.to_file
        tag = f"move {item.from_file} -> {item.to_file}"
        src_live = self._page_text(src_title)
        dst_live = self._page_text(dst_title)
        already = (
            dst_live is not None
            and src_live is not None
            and src_live.startswith("#REDIRECT")
            and ("[[" + dst_title + "]]") in src_live
        )
        if already:
            self._say("SKIP already-done " + tag)
            return "already", attempts
        if self._dry_run:
            if src_live is not None and dst_live is None:
                self._say("DRY would " + tag)
                return "would-move", attempts
            self._report(
                "move_state",
                f"{tag}: unexpected state src={src_live is not None} "
                f"dst={dst_live is not None}",
            )
            return "problem", attempts
        if item.summary_key not in self._summaries:
            self._report(
                "missing_summary",
                f"{item.summary_key} missing; {tag} stopped",
            )
            return "problem", attempts
        if attempts and pace_seconds:
            self._sleep(pace_seconds)
        attempts += 1
        try:
            client, site = self._ensure_site()
            src = client.FilePage(site, item.from_file)
            dst = client.FilePage(site, item.to_file)
            if src.exists() and not dst.exists():
                # The move action needs the full title including the
                # File: prefix, else it targets the main namespace
                src.move(
                    dst_title,
                    reason=self._summaries[item.summary_key],
                    noredirect=False,
                )
                self._say("DONE " + tag)
                self._touched.append(src_title)
                self._touched.append(dst_title)
                return "moved", attempts
            if not src.exists() and dst.exists():
                self._say("SKIP already-done " + tag)
                return "already", attempts
            self._report(
                "move_state",
                f"{tag}: unexpected state src.exists={src.exists()} "
                f"dst.exists={dst.exists()}",
            )
            return "problem", attempts
        except Exception as ex:
            self._report("move_failed", f"{tag}: {ex!r}")
            return "problem", attempts

    def purge(self):
        """Purge the cache for every title this publisher wrote."""
        self.purge_titles(self._touched)

    def purge_titles(self, titles):
        """Purge the cache for the given titles, batched.

        Callers that purge a set they chose themselves, such as
        every file in a category, pass the titles here; purge()
        passes the titles this publisher wrote.
        """
        if self._dry_run or not titles:
            return
        titles = list(dict.fromkeys(titles))
        try:
            _, site = self._ensure_site()
            batch = _COMMON["wiki_batch_size"]
            for start in range(0, len(titles), batch):
                request = site.simple_request(
                    action="purge",
                    titles="|".join(titles[start:start + batch]),
                )
                request.submit()
            self._say(f"purged {len(titles)} titles (batched)")
        except Exception as ex:
            self._report("purge_failed", repr(ex))
