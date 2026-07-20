# Contributing

## Setup

Install [pre-commit](https://pre-commit.com) to run all the checks

```bash
pip install pre-commit
pre-commit install
```

`pre-commit install` sets up a git hook so ruff and the unit tests run on every
commit. The same checks run in [GitHub Actions](.github/workflows/ci.yml) on
push and pull requests.

## Tests

The logic — digit entry, photo naming, resume state and argument validation —
is covered by unit tests that mock out the GPIO and camera, so they run on any
machine without a Raspberry Pi and without any real delay:

```bash
python3 -m unittest
```

## Lint & format

Run every check at once (as pre-commit and CI do):

```bash
pre-commit run --all-files
```
