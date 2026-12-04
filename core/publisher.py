"""Apply a plan to the wiki.

The publisher is the single write path for the news pipeline. It
resolves every edit summary by key from edit-summaries.yaml and
refuses to run when a key is missing, so nothing is written with an
invented summary. The collaborators that read the wiki or download
files are injected, which keeps the write logic testable offline.
"""

import time

from core.media import curl_cached
from core.wiki import live_text, login_wiki, wiki_client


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
