# Indigo Book Explorer

A MkDocs Material site: sidebar navigation, instant search, dark mode, and mobile support, generated from Markdown files.

## Local preview

1. Double-click `setup.bat` once (installs a private Python environment in this folder).
2. Double-click `serve.bat`, then open http://127.0.0.1:8000. It reloads as you edit.

## Loading the full manual (one time)

The `docs/` folder ships with a short starter. To replace it with the whole manual:

1. In your browser, open the **final** Indigo Book 2.0 page (published Aug. 31, 2022), choose **Save Page As -> "Webpage, HTML only"**.
2. Install pandoc once: `winget install JohnMacFarlane.Pandoc`, then reopen the window.
3. Drag the saved `.html` file onto **`convert.bat`**.
4. Read the report it prints: rules found (of 34), tables found (of 20), any cross-references it could not resolve.
5. Run `serve.bat` and spot-check a few rules and tables against the original.

Running the converter replaces everything in `docs/`, so do it before you make hand edits. After that, edit the Markdown files directly.

## Keeping it updated

Edit a `.md` file in `docs/`, then commit and push. The workflow in `.github/workflows/deploy.yml` republishes on every push to `main`. A new Part or table group is a new `.md` file plus one line under `nav:` in `mkdocs.yml`.

## Handoff notes (fill these in)

- Owners of the GitHub organization/repository: _______
- Where the site is published: _______
- Source of the text and edition used: _______
- Last reviewed against the original: _______

## Content license

The manual text is public domain (CC0), dedicated by Public.Resource.Org, Inc. The config and scripts here are free to use and modify.
