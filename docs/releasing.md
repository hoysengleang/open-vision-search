# Releasing

A release publishes the same code in two places:

- **PyPI**, as `openvisionsearch`: `pip install openvisionsearch`
- **GitHub Container Registry**, as `ghcr.io/hoysengleang/open-vision-search`

Both come from `.github/workflows/release.yml`, which runs when a tag like
`v0.2.0` is pushed.

## One-time setup

PyPI publishing uses
[Trusted Publishing](https://docs.pypi.org/trusted-publishers/): GitHub proves
to PyPI which repository and workflow is asking, so no API token exists to
leak or rotate.

1. On PyPI, go to **Your account → Publishing → Add a new pending publisher**,
   and enter:
   - PyPI project name: `openvisionsearch`
   - Owner: `hoysengleang`
   - Repository name: `open-vision-search`
   - Workflow name: `release.yml`
   - Environment name: `pypi`
2. On GitHub, under **Settings → Environments**, create an environment named
   `pypi`. Adding yourself as a required reviewer means every publish waits
   for your click.

The Docker job needs nothing extra: it pushes with the workflow's own
`GITHUB_TOKEN`. After the first push, open the package on GitHub and set its
visibility to public if you want `docker pull` to work without logging in.

## Every release

1. Set `__version__` in `openvisionsearch/__init__.py`. The release job refuses
   a tag that doesn't match it.
2. Move the `Unreleased` notes in `CHANGELOG.md` under the new version.
3. Check locally:

   ```bash
   python -m pytest
   python -m build && python -m twine check dist/*
   ```

4. Commit, then tag and push:

   ```bash
   git tag v0.2.0
   git push origin main v0.2.0
   ```

5. Watch the **Release** workflow. A version uploaded to PyPI can never be
   uploaded again, even after deletion, so if something is wrong, fix it and
   release the next patch version.
