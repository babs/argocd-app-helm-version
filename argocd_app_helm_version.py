#!/usr/bin/env python3

__version__ = "0.1.0"

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import IO, Any

import requests
import ruamel.yaml
import structlog
import structlog.dev
import structlog.processors
import yaml
from packaging import version

log = structlog.get_logger()
yaml_handler = ruamel.yaml.YAML()
yaml_handler.width = 4096
yaml_handler.indent(mapping=2, sequence=4, offset=2)

CACHE_DIR = Path.home() / ".cache" / "argocd-helm-version"
CACHE_TTL = 300


def _get_cache_path(repo_url: str) -> Path:
    """Get cache file path for a repo URL"""
    url_hash = hashlib.sha256(repo_url.encode()).hexdigest()[:16]
    return CACHE_DIR / f"{url_hash}.json"


def _make_json_serializable(obj: Any) -> Any:
    """Convert non-JSON-serializable objects to serializable format"""
    if isinstance(obj, dict):
        return {k: _make_json_serializable(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_make_json_serializable(item) for item in obj]
    elif hasattr(obj, "isoformat"):
        return obj.isoformat()
    else:
        return obj


def _get_cached_index(repo_url: str) -> dict[str, Any] | None:
    """Get cached helm index if valid"""
    cache_file = _get_cache_path(repo_url)
    if not cache_file.exists():
        return None

    try:
        with open(cache_file) as f:
            cached: dict[str, Any] = json.load(f)

        if time.time() - cached["timestamp"] < CACHE_TTL:
            log.debug("cache_hit", repo_url=repo_url)
            data: dict[str, Any] = cached["data"]
            return data
        else:
            log.debug("cache_expired", repo_url=repo_url)
            cache_file.unlink(missing_ok=True)
            return None
    except Exception as e:
        log.warning("cache_read_error", error=str(e), repo_url=repo_url)
        cache_file.unlink(missing_ok=True)
        return None


def _save_to_cache(repo_url: str, data: dict[str, Any]) -> None:
    """Save helm index to cache"""
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_file = _get_cache_path(repo_url)

        cached = {
            "timestamp": time.time(),
            "repo_url": repo_url,
            "data": _make_json_serializable(data),
        }

        with open(cache_file, "w") as f:
            json.dump(cached, f)

        log.debug("cache_saved", repo_url=repo_url)
    except Exception as e:
        log.warning("cache_write_error", error=str(e))


def parse_helm_index(repo_url: str, use_cache: bool = True) -> dict[str, Any] | None:
    """Fetch and parse helm repository index.yaml"""
    if not repo_url.endswith("/"):
        repo_url += "/"

    if use_cache:
        cached = _get_cached_index(repo_url)
        if cached is not None:
            return cached

    index_url = f"{repo_url}index.yaml"
    try:
        response = requests.get(index_url, timeout=10)
        response.raise_for_status()
        result: dict[str, Any] = yaml.safe_load(response.content)

        if use_cache:
            _save_to_cache(repo_url, result)

        return result
    except Exception as e:
        log.error("failed_to_fetch_index", repo_url=repo_url, error=str(e))
        return None


def get_latest_chart_version(repo_url: str, chart_name: str, use_cache: bool = True) -> str | None:
    """Get latest version of a chart from helm repository"""
    index = parse_helm_index(repo_url, use_cache=use_cache)
    if not index or "entries" not in index:
        return None

    if chart_name not in index["entries"]:
        log.warning("chart_not_found", chart=chart_name, repo=repo_url)
        return None

    all_versions = [entry["version"] for entry in index["entries"][chart_name]]

    stable_versions = []
    for v in all_versions:
        try:
            parsed = version.parse(v)
            if not parsed.is_prerelease:
                stable_versions.append(v)
        except Exception:
            continue

    if not stable_versions:
        log.warning("no_stable_versions", chart=chart_name, total=len(all_versions))
        stable_versions = all_versions

    try:
        latest: str = max(stable_versions, key=lambda v: version.parse(v))
        return latest
    except Exception as e:
        log.error("version_parse_error", chart=chart_name, error=str(e))
        return None


def check_application(app_file: Path, use_cache: bool = True) -> list[dict[str, Any]]:
    """Parse ArgoCD application and check chart version"""
    results = []
    try:
        with open(app_file) as f:
            docs = list(yaml.safe_load_all(f))

        for doc in docs:
            if not doc or doc.get("kind") != "Application":
                continue

            spec = doc.get("spec", {})
            sources_to_check = []

            if "source" in spec:
                sources_to_check = [(spec["source"], "source", 0)]
            elif "sources" in spec:
                sources_to_check = [(s, "sources", idx) for idx, s in enumerate(spec["sources"])]

            for source, source_key, source_index in sources_to_check:
                chart_name = source.get("chart")
                repo_url = source.get("repoURL")
                current_version = source.get("targetRevision")

                if not all([chart_name, repo_url, current_version]):
                    continue

                if repo_url.startswith("oci://"):
                    log.debug("skipping_oci", app=doc["metadata"]["name"], repo=repo_url, source_index=source_index)
                    continue

                latest_version = get_latest_chart_version(repo_url, chart_name, use_cache=use_cache)

                if latest_version is None:
                    results.append(
                        {
                            "name": doc["metadata"]["name"],
                            "chart": chart_name,
                            "current": current_version,
                            "latest": "ERROR",
                            "status": "error",
                            "file": str(app_file),
                            "source_key": source_key,
                            "source_index": source_index,
                            "repo_url": repo_url,
                        }
                    )
                    continue

                try:
                    is_latest = version.parse(current_version) >= version.parse(latest_version)
                    status = "up-to-date" if is_latest else "outdated"
                except Exception:
                    is_latest = current_version == latest_version
                    status = "up-to-date" if is_latest else "outdated"

                results.append(
                    {
                        "name": doc["metadata"]["name"],
                        "chart": chart_name,
                        "current": current_version,
                        "latest": latest_version,
                        "status": status,
                        "file": str(app_file),
                        "source_key": source_key,
                        "source_index": source_index,
                        "repo_url": repo_url,
                    }
                )

        return results

    except Exception as e:
        log.error("failed_to_parse", file=str(app_file), error=str(e))
        return []


def update_application(app_file: Path, new_version: str, source_key: str, source_index: int = 0) -> bool:
    """Update targetRevision in ArgoCD application preserving YAML structure"""
    try:
        fp: IO[bytes] = open(app_file, "rb+")
        try:
            docs = list(yaml_handler.load_all(fp))

            updated = False
            for doc in docs:
                if not doc or doc.get("kind") != "Application":
                    continue

                spec = doc.get("spec", {})

                if source_key == "source" and "source" in spec:
                    spec["source"]["targetRevision"] = new_version
                    updated = True
                elif source_key == "sources" and "sources" in spec and len(spec["sources"]) > source_index:
                    spec["sources"][source_index]["targetRevision"] = new_version
                    updated = True

            if updated:
                fp.seek(0)
                yaml_handler.dump_all(docs, fp)
                fp.truncate()
                return True

            return False

        finally:
            fp.close()

    except Exception as e:
        log.error("failed_to_update", file=str(app_file), error=str(e))
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Check and update helm chart versions in ArgoCD applications")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "paths",
        nargs="*",
        help="Files or directories to check (dirs scanned recursively for .yaml, default: current dir)",
    )
    parser.add_argument(
        "--update", "-u", action="store_true", help="Update targetRevision in place for outdated charts"
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable verbose logging")
    parser.add_argument(
        "--exclude-chart",
        action="append",
        default=[],
        metavar="CHART",
        help="Exclude chart by name (can be specified multiple times)",
    )
    parser.add_argument(
        "--exclude-repo",
        action="append",
        default=[],
        metavar="REPO",
        help="Exclude repo by URL or domain (can be specified multiple times)",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable caching of Helm repository index (default: cache enabled with 5min TTL)",
    )
    parser.add_argument(
        "--sort-by",
        "-s",
        choices=["app", "chart"],
        default="app",
        help="Sort output by application name or chart name (default: app)",
    )
    args = parser.parse_args()

    renderer: structlog.dev.ConsoleRenderer | structlog.processors.JSONRenderer
    if sys.stdout.isatty():
        renderer = structlog.dev.ConsoleRenderer()
    else:
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[structlog.processors.add_log_level, structlog.processors.TimeStamper(fmt="iso"), renderer]
    )

    yaml_files = []
    paths_to_check = [Path(p) for p in args.paths] if args.paths else [Path(".")]

    for path in paths_to_check:
        if not path.exists():
            log.error("path_not_found", path=str(path))
            sys.exit(1)

        if path.is_file():
            yaml_files.append(path)
        elif path.is_dir():
            yaml_files.extend(path.rglob("*.yaml"))
        else:
            log.error("invalid_path", path=str(path))
            sys.exit(1)

    yaml_files = sorted(set(yaml_files))

    log.info(
        "scanning_applications",
        count=len(yaml_files),
        update_mode=args.update,
        exclude_charts=args.exclude_chart if args.exclude_chart else None,
        exclude_repos=args.exclude_repo if args.exclude_repo else None,
    )

    results = []
    use_cache = not args.no_cache

    for idx, yaml_file in enumerate(yaml_files, 1):
        log.info("checking_file", progress=f"{idx}/{len(yaml_files)}", file=str(yaml_file))

        start_time = time.time()
        file_results = check_application(yaml_file, use_cache=use_cache)
        duration = time.time() - start_time

        for result in file_results:
            log.info(
                "check_complete",
                file=str(yaml_file),
                app=result["name"],
                chart=result["chart"],
                current_version=result["current"],
                latest_version=result["latest"],
                status=result["status"],
                duration_seconds=f"{duration:.2f}",
                repo=result.get("repo_url", "unknown"),
                source_index=result.get("source_index", 0),
            )

            if result["chart"] in args.exclude_chart:
                log.debug("excluding_chart", chart=result["chart"], app=result["name"])
                continue

            excluded_by_repo = False
            for exclude_repo in args.exclude_repo:
                repo_url = result.get("repo_url", "")
                if exclude_repo in repo_url:
                    log.debug("excluding_repo", repo=repo_url, pattern=exclude_repo, app=result["name"])
                    excluded_by_repo = True
                    break

            if not excluded_by_repo:
                results.append(result)

    outdated = [r for r in results if r["status"] == "outdated"]
    uptodate = [r for r in results if r["status"] == "up-to-date"]
    errors = [r for r in results if r["status"] == "error"]

    updated_count = 0

    if sys.stdout.isatty():
        print("\n" + "=" * 80)
        print("HELM CHART VERSION REPORT")
        if args.update:
            print(" (UPDATE MODE)")
        print("=" * 80 + "\n")

        if outdated:
            print("📦 OUTDATED CHARTS:")
            print()

            sort_key = "name" if args.sort_by == "app" else "chart"
            outdated_sorted = sorted(outdated, key=lambda x: x[sort_key])

            table_data = []
            for r in outdated_sorted:
                status_icon = "\033[33m!\033[0m"
                if args.update:
                    log.info(
                        "updating_version",
                        app=r["name"],
                        chart=r["chart"],
                        current=r["current"],
                        new=r["latest"],
                        source_index=r["source_index"],
                    )
                    if update_application(Path(r["file"]), r["latest"], r["source_key"], r["source_index"]):
                        status_icon = "✅"
                        updated_count += 1
                    else:
                        status_icon = "❌"

                table_data.append([status_icon, r["name"], r["chart"], r["current"], r["latest"], r["file"]])

            if table_data:
                col_widths = [
                    1,
                    max(len(row[1]) for row in table_data + [["", "Application", "", "", "", ""]]),
                    max(len(row[2]) for row in table_data + [["", "", "Chart", "", "", ""]]),
                    max(len(row[3]) for row in table_data + [["", "", "", "Current", "", ""]]),
                    max(len(row[4]) for row in table_data + [["", "", "", "", "Latest", ""]]),
                    max(len(row[5]) for row in table_data + [["", "", "", "", "", "File"]]),
                ]

                print(
                    f"  {'':>{col_widths[0]}}"
                    f"  {'Application':<{col_widths[1]}}"
                    f"  {'Chart':<{col_widths[2]}}"
                    f"  {'Current':<{col_widths[3]}}"
                    f"  {'Latest':<{col_widths[4]}}"
                    f"  {'File':<{col_widths[5]}}"
                )
                print(
                    f"  {'-' * col_widths[0]}"
                    f"  {'-' * col_widths[1]}"
                    f"  {'-' * col_widths[2]}"
                    f"  {'-' * col_widths[3]}"
                    f"  {'-' * col_widths[4]}"
                    f"  {'-' * col_widths[5]}"
                )

                for row in table_data:
                    print(
                        f"  {row[0]}"
                        f"  {row[1]:<{col_widths[1]}}"
                        f"  {row[2]:<{col_widths[2]}}"
                        f"  {row[3]:<{col_widths[3]}}"
                        f"  {row[4]:<{col_widths[4]}}"
                        f"  {row[5]:<{col_widths[5]}}"
                    )
            print()

        if uptodate:
            print("✅ UP-TO-DATE CHARTS:")
            print()

            sort_key = "name" if args.sort_by == "app" else "chart"
            uptodate_sorted = sorted(uptodate, key=lambda x: x[sort_key])

            table_data = []
            for r in uptodate_sorted:
                table_data.append(["\033[32m✓\033[0m", r["name"], r["chart"], r["current"], r["file"]])

            if table_data:
                col_widths = [
                    1,
                    max(len(row[1]) for row in table_data + [["", "Application", "", "", ""]]),
                    max(len(row[2]) for row in table_data + [["", "", "Chart", "", ""]]),
                    max(len(row[3]) for row in table_data + [["", "", "", "Version", ""]]),
                    max(len(row[4]) for row in table_data + [["", "", "", "", "File"]]),
                ]

                print(
                    f"  {'':>{col_widths[0]}}"
                    f"  {'Application':<{col_widths[1]}}"
                    f"  {'Chart':<{col_widths[2]}}"
                    f"  {'Version':<{col_widths[3]}}"
                    f"  {'File':<{col_widths[4]}}"
                )
                print(
                    f"  {'-' * col_widths[0]}"
                    f"  {'-' * col_widths[1]}"
                    f"  {'-' * col_widths[2]}"
                    f"  {'-' * col_widths[3]}"
                    f"  {'-' * col_widths[4]}"
                )

                for row in table_data:
                    print(
                        f"  {row[0]}"
                        f"  {row[1]:<{col_widths[1]}}"
                        f"  {row[2]:<{col_widths[2]}}"
                        f"  {row[3]:<{col_widths[3]}}"
                        f"  {row[4]:<{col_widths[4]}}"
                    )
            print()

        if errors:
            print("❌ ERRORS:")
            for r in errors:
                print(f"  ✗  {r['name']:<25} {r['chart']:<30} (failed to check)")
            print()

        summary = (
            f"Total: {len(results)} | Outdated: {len(outdated)} | Up-to-date: {len(uptodate)} | Errors: {len(errors)}"
        )
        if args.update and updated_count > 0:
            summary += f" | Updated: {updated_count}"

        print("=" * 80)
        print(summary)
        print("=" * 80 + "\n")
    else:
        if outdated and args.update:
            for r in outdated:
                log.info(
                    "updating_version",
                    app=r["name"],
                    chart=r["chart"],
                    current=r["current"],
                    new=r["latest"],
                    source_index=r["source_index"],
                )
                if update_application(Path(r["file"]), r["latest"], r["source_key"], r["source_index"]):
                    updated_count += 1

    if args.update and updated_count > 0:
        log.info("update_complete", count=updated_count)

    if outdated and not args.update:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
