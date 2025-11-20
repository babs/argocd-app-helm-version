# Contributing

## Adding Changelog Entries

We use [towncrier](https://towncrier.readthedocs.io/) for changelog management:

```bash
# Add a feature
echo "Added --no-cache flag for fresh fetches" > changelog.d/123.feature

# Add a bugfix
echo "Fixed cache expiration logic" > changelog.d/124.bugfix

# Types: feature, bugfix, doc, removal, misc
# Filename: {issue_number}.{type} or {short_description}.{type}
```

## Building Changelog

```bash
# Preview changelog (doesn't modify files)
towncrier build --draft --version=0.2.0

# Build and update CHANGELOG.md
towncrier build --version=0.2.0
```
