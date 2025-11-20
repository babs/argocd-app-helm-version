# argocd-app-helm-version

[![CI](https://github.com/babs/argocd-app-helm-version/workflows/CI/badge.svg)](https://github.com/babs/argocd-app-helm-version/actions)
[![codecov](https://codecov.io/gh/babs/argocd-app-helm-version/branch/main/graph/badge.svg)](https://codecov.io/gh/babs/argocd-app-helm-version)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://github.com/astral-sh/ruff)

Check and update Helm chart versions in ArgoCD Application manifests.

## TL;DR

```bash
# Install from GitHub
pipx install git+https://github.com/babs/argocd-app-helm-version.git
# or: pip install git+https://github.com/babs/argocd-app-helm-version.git

# Usage (recursively scans current directory for .yaml files)
argocd-app-helm-version                      # Check all apps
argocd-app-helm-version --update             # Update outdated charts
argocd-app-helm-version -u                   # Update (short alias)

# Dev setup & test
uv venv && . .venv/bin/activate && uv pip install -e .[dev]
pytest tests/ -v
```

## Installation

```bash
# Install as CLI tool with pipx (recommended)
pipx install .

# Or with uv
uv pip install .

# Or with pip
pip install .
```

After installation, use `argocd-app-helm-version` command instead of `./argocd-app-helm-version.py`.

## Features

- Fetches latest stable versions from Helm repositories
- **Intelligent caching** - 5min TTL for Helm index.yaml (configurable via `--no-cache`)
- Compares current vs latest chart versions
- Updates `targetRevision` in-place while preserving YAML structure
- Supports both `source` and `sources` (multi-source apps)
- **Checks all Helm chart sources** in multi-source apps (not just the first one)
- **Flexible path handling** - accepts files, directories, or mix of both (dirs scanned recursively)
- Excludes pre-release versions by default
- Structured logging (JSON for non-TTY, human-readable for TTY)
- Exit code 1 if outdated charts found (useful for CI)

## Usage

```bash
# Check all apps (recursively scans current directory)
./argocd_app_helm_version.py

# Scan specific directory
./argocd_app_helm_version.py ./00-argo-apps

# Check specific file
./argocd_app_helm_version.py path/to/app.yaml

# Check multiple files and directories
./argocd_app_helm_version.py ./apps ./monitoring/prometheus.yaml

# Update outdated charts
./argocd_app_helm_version.py --update
./argocd_app_helm_version.py -u

# Disable cache (force fresh fetch)
./argocd_app_helm_version.py --no-cache

# Exclude charts
./argocd_app_helm_version.py --exclude-chart prometheus --exclude-chart grafana

# Exclude repos
./argocd_app_helm_version.py --exclude-repo "charts.gitlab.io"

# Show version
./argocd_app_helm_version.py --version

# Verbose logging
./argocd_app_helm_version.py -v
```

## Output

```
================================================================================
HELM CHART VERSION REPORT
================================================================================

📦 OUTDATED CHARTS:
  ⚠️  my-app                    prometheus                     15.0.0 → 15.2.1
      00-argo-apps/monitoring/prometheus.yaml

✅ UP-TO-DATE CHARTS:
  ✓  other-app                  grafana                        6.50.0

================================================================================
Total: 2 | Outdated: 1 | Up-to-date: 1 | Errors: 0
================================================================================
```

## Caching

Helm repository `index.yaml` files are cached in `~/.cache/argocd-helm-version/` with a **5-minute TTL** to reduce network requests and improve performance.

- **Cache location**: `~/.cache/argocd-helm-version/`
- **TTL**: 300 seconds (5 minutes)
- **Disable**: Use `--no-cache` flag
- **Clear cache**: `rm -rf ~/.cache/argocd-helm-version/`
- **Auto-recovery**: Corrupted or expired cache files are automatically cleaned up

## Requirements

- Python 3.10+
- Dependencies: pyyaml, requests, packaging, structlog, ruamel.yaml

## Development

```bash
# Setup (one-liner)
uv venv && . .venv/bin/activate && uv pip install -e .[dev]

# Or step by step
uv venv
source .venv/bin/activate
uv pip install -e .[dev]

# Install pre-commit hooks (requires git init first)
uv run pre-commit install

# Run tests with coverage
uv run pytest tests/ -v

# View coverage report
open htmlcov/index.html

# Run all pre-commit checks (ruff, mypy, yaml, etc.)
uv run pre-commit run --all-files
```

**Code Quality:**
- **CI/CD**: GitHub Actions (tests on Python 3.10-3.13, quality checks, pre-commit)
- **Test coverage**: codecov integration
- **Type checking**: mypy strict mode
- **Linting**: ruff + pre-commit hooks
- **Security**: detect-secrets, private-key checks
- **Changelog**: towncrier for structured release notes
- **Releases**: Automated on git tags (GitHub Releases + PyPI)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for changelog management and [RELEASE.md](RELEASE.md) for the release process.

## Limitations

- OCI registries not supported (skipped automatically)
- Requires HTTP(S) accessible Helm repositories
