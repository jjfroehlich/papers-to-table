# papers-to-table documentation

This directory is the source for the local/static MkDocs Material site. The
repository-root `.readthedocs.yaml` also makes the same site deployable on Read
the Docs without changing the local workflow.

## Build And Preview

After app installation, install optional docs dependencies into the managed environment:

```bash
python scripts/papers_to_table.py exec python -m pip install -r tools/docs/requirements.txt
```

Serve locally:

```bash
python scripts/papers_to_table.py docs serve
```

Build static site:

```bash
python scripts/papers_to_table.py docs build
```

Direct MkDocs commands from the repo root:

```bash
python scripts/papers_to_table.py exec python -m mkdocs serve -f tools/docs/mkdocs.yml
python scripts/papers_to_table.py exec python -m mkdocs build -f tools/docs/mkdocs.yml
```

## Read the Docs Hosting

The checked-in `.readthedocs.yaml` configures Read the Docs to:

- build on Ubuntu 24.04 with Python 3.12;
- install the pinned documentation dependencies from
  `tools/docs/requirements.txt`; and
- build the manual from `tools/docs/mkdocs.yml`.

After the repository is public, import it into Read the Docs Community through
the Read the Docs GitHub integration. Community projects and their generated
documentation are public. Hosting directly from a private repository requires
Read the Docs Business instead.

Before importing into Read the Docs Community:

1. make the GitHub repository public;
2. add or confirm the intended open-source license; and
3. commit and push `.readthedocs.yaml` together with the MkDocs configuration,
   requirements, and documentation sources.

Read the Docs supplies `READTHEDOCS_CANONICAL_URL` during hosted builds. The
MkDocs configuration uses it as the canonical site URL while keeping the local
build valid when that variable is absent.

For documentation-only environments (including Read the Docs), install `tools/docs/requirements.txt` into a separate Python environment and run MkDocs there; application setup is unnecessary.

## Companion UI and platform checks

After installing the app, build the Agent Kit review UI with:

```bash
python scripts/papers_to_table.py exec npm --prefix skills/papers-to-table-agent-kit/review_app run build
```

The portable skill includes prebuilt review assets; users do not need this build step.

The manually dispatched **Native security contracts** workflow tests Windows, Ubuntu and macOS with disposable inputs and no model inference. Its `scripts/security-test-requirements.txt` dependencies are for validation only. Check each platform's actual results before claiming support; a PDFium test alone does not validate Docling or OCR. Native workers require Windows Job Object or POSIX resource-limit support.
