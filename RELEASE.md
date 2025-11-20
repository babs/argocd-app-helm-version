# Release Process

## PyPI Setup (One-time)

### 1. Configure Trusted Publishing

[PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/) setup:

1. Go to https://pypi.org/manage/account/publishing/
2. Add a new publisher:
   - **PyPI Project Name**: `argocd-app-helm-version`
   - **Owner**: `babs`
   - **Repository**: `argocd-app-helm-version`
   - **Workflow**: `release.yml`
   - **Environment**: (leave empty)

### 2. Configure Repository Variables

Set PyPI repository URL in GitHub:

1. Go to repository Settings → Secrets and variables → Actions → Variables
2. Add repository variable:
   - **Name**: `PYPI_REPOSITORY`
   - **Value**: `https://upload.pypi.org/legacy/` (production)
   - Or: `https://test.pypi.org/legacy/` (testing)

**Note**: If `PYPI_REPOSITORY` is not set, PyPI defaults to production (upload.pypi.org).

## Creating a Release

### Automatic (via Git Tag)

1. Update changelog: `towncrier build --version=X.Y.Z`
2. Commit: `git commit -am "Release X.Y.Z"`
3. Tag: `git tag vX.Y.Z`
4. Push: `git push && git push --tags`
5. GitHub Actions will:
   - Build package
   - Publish to PyPI (via GitHub OIDC)
   - Create GitHub Release (from CHANGELOG.md or auto-generated notes)

### Manual Trigger

You can also manually trigger a release from GitHub Actions:

1. Go to Actions → Release workflow
2. Click "Run workflow"
3. Select branch/tag to release

**Note**: Changelog is extracted from CHANGELOG.md. If no entry exists for the version, GitHub auto-generates release notes from commits.
