# Working on ssab

*   Follow the [Google Python style guide][python],
    [Google Go style guide][go], [Google Markdown style guide][markdown], and
    [Microsoft Writing Style Guide][microsoft]. Apply Google's rules to code
    and Markdown mechanics, and Microsoft's guidance to prose wording.
*   For normal work, read the relevant local style skill entry point and only
    the references it selects for the question or change:
    [Google Python](.agents/skills/google-python-style/SKILL.md),
    [Google Go](.agents/skills/google-go-style/SKILL.md),
    [Google Markdown](.agents/skills/google-markdown-style/SKILL.md), and
    [Microsoft writing](.agents/skills/microsoft-writing-style/SKILL.md).
    These skills provide offline references and document standalone refresh
    commands. Run every Python command through `uv run`; do not invoke
    `python` or `python3` directly. Use `uv run` for style-reference checks,
    rebuilds, module compilation, and tests. Refresh a reference when an update
    is needed, then use its documented check or rebuild command. When adopting
    a newer Google source revision, update its pinned revision and date in
    `tools/style-guides/refresh_google_styleguides.py`, then run
    `uv run python tools/style-guides/refresh_google_styleguides.py --refresh`
    and verify the generated copies offline with
    `uv run python tools/style-guides/refresh_google_styleguides.py --check`.
*   Keep documentation evergreen. Name conventions, invariants,
    and discovery commands instead of listing volatile details
    such as module inventories, versions, or counts. Point at
    the file that carries a list instead of copying the list.
    Use short sentences, active voice, sentence-style headings,
    and direct instructions.
*   Write brief, clear code. Use comments to explain behavior and constraints.
    Omit the final period in code comments. Keep conversation reasoning and
    requests out of source code, documentation, and commit messages.
*   Keep code and documentation evergreen. Keep personal names, dates,
    provenance, and operator-specific values out of source and documentation.
    Keep credentials, operator identity, site settings, and machine paths in
    local configuration. Use placeholders in configuration examples.
*   Write self-contained, Gerrit-style commits that build and work
    independently. Follow the [Gerrit guide to crafting
    changes][gerrit]. Keep subjects short and imperative. Keep bodies
    succinct, and explain why the change is needed. Compile Python modules
    with `uv run python -m compileall .`,
    run tests with `uv run python -m unittest discover -s tests`, and build Go
    tools.
*   Before pushing commits, run `git lfs push --all origin` first, then
    `git push`. The remote rejects a push that references LFS objects it
    does not have yet, so a commit that adds or updates a file in `data/`
    cannot be pushed on its own.
[python]: https://google.github.io/styleguide/pyguide.html
[go]: https://google.github.io/styleguide/go/
[markdown]: https://google.github.io/styleguide/docguide/style.html
[microsoft]: https://learn.microsoft.com/en-us/style-guide/welcome/
[gerrit]: https://gerrit-review.googlesource.com/Documentation/dev-crafting-changes.html
