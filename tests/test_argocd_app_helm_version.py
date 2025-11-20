#!/usr/bin/env python3

import importlib.util
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

script_path = Path(__file__).parent.parent / "argocd_app_helm_version.py"
spec = importlib.util.spec_from_file_location("argocd_app_helm_version", script_path)
if spec is None or spec.loader is None:
    raise ImportError(f"Cannot load module from {script_path}")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


@pytest.fixture
def mock_helm_index():
    return {
        "apiVersion": "v1",
        "entries": {
            "prometheus": [
                {"version": "15.2.1", "appVersion": "2.40.0"},
                {"version": "15.1.0", "appVersion": "2.39.0"},
                {"version": "15.0.0", "appVersion": "2.38.0"},
                {"version": "16.0.0-beta1", "appVersion": "2.41.0"},
            ],
            "grafana": [
                {"version": "6.50.0", "appVersion": "9.3.0"},
                {"version": "6.49.0", "appVersion": "9.2.0"},
            ],
        },
    }


@pytest.fixture
def fixtures_dir():
    return Path(__file__).parent / "fixtures"


class TestParseHelmIndex:
    def test_parse_helm_index_success(self, mock_helm_index):
        with patch.object(app.requests, "get") as mock_get:
            mock_response = Mock()
            mock_response.content = str(mock_helm_index).encode()
            mock_response.raise_for_status = Mock()
            mock_get.return_value = mock_response

            with patch.object(app.yaml, "safe_load", return_value=mock_helm_index):
                result = app.parse_helm_index("https://example.com/charts", use_cache=False)

            assert result == mock_helm_index
            mock_get.assert_called_once_with("https://example.com/charts/index.yaml", timeout=10)

    def test_parse_helm_index_adds_trailing_slash(self, mock_helm_index):
        with patch.object(app.requests, "get") as mock_get:
            mock_response = Mock()
            mock_response.content = str(mock_helm_index).encode()
            mock_response.raise_for_status = Mock()
            mock_get.return_value = mock_response

            with patch.object(app.yaml, "safe_load", return_value=mock_helm_index):
                app.parse_helm_index("https://example.com/charts", use_cache=False)

            mock_get.assert_called_once_with("https://example.com/charts/index.yaml", timeout=10)

    def test_parse_helm_index_http_error(self):
        with patch.object(app.requests, "get") as mock_get:
            mock_get.side_effect = Exception("Network error")
            result = app.parse_helm_index("https://example.com/charts", use_cache=False)
            assert result is None


class TestGetLatestChartVersion:
    def test_get_latest_stable_version(self, mock_helm_index):
        with patch.object(app, "parse_helm_index", return_value=mock_helm_index):
            version = app.get_latest_chart_version("https://example.com", "prometheus")
            assert version == "15.2.1"

    def test_get_latest_version_excludes_prerelease(self, mock_helm_index):
        with patch.object(app, "parse_helm_index", return_value=mock_helm_index):
            version = app.get_latest_chart_version("https://example.com", "prometheus")
            assert version != "16.0.0-beta1"

    def test_get_latest_version_chart_not_found(self, mock_helm_index):
        with patch.object(app, "parse_helm_index", return_value=mock_helm_index):
            version = app.get_latest_chart_version("https://example.com", "nonexistent")
            assert version is None

    def test_get_latest_version_invalid_index(self):
        with patch.object(app, "parse_helm_index", return_value=None):
            version = app.get_latest_chart_version("https://example.com", "prometheus")
            assert version is None

    def test_get_latest_version_no_entries(self):
        with patch.object(app, "parse_helm_index", return_value={}):
            version = app.get_latest_chart_version("https://example.com", "prometheus")
            assert version is None


class TestCheckApplication:
    def test_check_single_source_app(self, fixtures_dir):
        app_file = fixtures_dir / "app-single-source.yaml"

        with patch.object(app, "get_latest_chart_version", return_value="15.2.1"):
            results = app.check_application(app_file)

        assert len(results) == 1
        result = results[0]
        assert result["name"] == "prometheus"
        assert result["chart"] == "prometheus"
        assert result["current"] == "15.0.0"
        assert result["latest"] == "15.2.1"
        assert result["status"] == "outdated"
        assert result["source_key"] == "source"
        assert result["source_index"] == 0

    def test_check_multi_source_app(self, fixtures_dir):
        app_file = fixtures_dir / "app-multi-source.yaml"

        with patch.object(app, "get_latest_chart_version", return_value="6.50.0"):
            results = app.check_application(app_file)

        assert len(results) == 1
        result = results[0]
        assert result["name"] == "grafana"
        assert result["chart"] == "grafana"
        assert result["current"] == "6.50.0"
        assert result["latest"] == "6.50.0"
        assert result["status"] == "up-to-date"
        assert result["source_key"] == "sources"
        assert result["source_index"] == 0

    def test_check_oci_app_skipped(self, fixtures_dir):
        app_file = fixtures_dir / "app-oci.yaml"
        results = app.check_application(app_file)
        assert results == []

    def test_check_invalid_app(self, fixtures_dir):
        app_file = fixtures_dir / "invalid-app.yaml"
        results = app.check_application(app_file)
        assert results == []

    def test_check_app_version_error(self, fixtures_dir):
        app_file = fixtures_dir / "app-single-source.yaml"

        with patch.object(app, "get_latest_chart_version", return_value=None):
            results = app.check_application(app_file)

        assert len(results) == 1
        result = results[0]
        assert result["status"] == "error"
        assert result["latest"] == "ERROR"

    def test_check_multi_helm_source_app(self, fixtures_dir):
        app_file = fixtures_dir / "app-multi-helm-source.yaml"

        def mock_get_version(repo_url, chart_name, use_cache=True):
            if chart_name == "prometheus":
                return "15.2.1"
            elif chart_name == "grafana":
                return "6.51.0"
            return None

        with patch.object(app, "get_latest_chart_version", side_effect=mock_get_version):
            results = app.check_application(app_file)

        assert len(results) == 2
        assert results[0]["name"] == "multi-chart-app"
        assert results[0]["chart"] == "prometheus"
        assert results[0]["current"] == "15.0.0"
        assert results[0]["latest"] == "15.2.1"
        assert results[0]["status"] == "outdated"
        assert results[0]["source_key"] == "sources"
        assert results[0]["source_index"] == 0

        assert results[1]["name"] == "multi-chart-app"
        assert results[1]["chart"] == "grafana"
        assert results[1]["current"] == "6.50.0"
        assert results[1]["latest"] == "6.51.0"
        assert results[1]["status"] == "outdated"
        assert results[1]["source_key"] == "sources"
        assert results[1]["source_index"] == 1


class TestCaching:
    def test_cache_with_datetime_objects(self, tmp_path, monkeypatch):
        from datetime import datetime

        monkeypatch.setattr(app, "CACHE_DIR", tmp_path)

        helm_index_with_datetime = {
            "apiVersion": "v1",
            "entries": {
                "test-chart": [
                    {
                        "version": "1.0.0",
                        "created": datetime(2024, 1, 1, 12, 0, 0),
                    }
                ]
            },
            "generated": datetime(2024, 1, 1, 12, 0, 0),
        }

        app._save_to_cache("https://example.com/charts/", helm_index_with_datetime)
        cached = app._get_cached_index("https://example.com/charts/")

        assert cached is not None
        assert cached["apiVersion"] == "v1"
        assert "test-chart" in cached["entries"]

    def test_cache_corrupted_file_recovery(self, tmp_path, monkeypatch):
        monkeypatch.setattr(app, "CACHE_DIR", tmp_path)

        cache_file = app._get_cache_path("https://example.com/charts/")
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text("corrupted json data{{{")

        cached = app._get_cached_index("https://example.com/charts/")

        assert cached is None
        assert not cache_file.exists()

    def test_cache_expired_file_cleanup(self, tmp_path, monkeypatch):
        import time

        monkeypatch.setattr(app, "CACHE_DIR", tmp_path)
        monkeypatch.setattr(app, "CACHE_TTL", 1)

        helm_index = {"apiVersion": "v1", "entries": {}}
        app._save_to_cache("https://example.com/charts/", helm_index)

        time.sleep(1.1)

        cache_file = app._get_cache_path("https://example.com/charts/")
        assert cache_file.exists()

        cached = app._get_cached_index("https://example.com/charts/")

        assert cached is None
        assert not cache_file.exists()


class TestPathHandling:
    def test_accepts_file_path(self, fixtures_dir):
        app_file = fixtures_dir / "app-single-source.yaml"

        with patch.object(app, "get_latest_chart_version", return_value="15.2.1"):
            results = app.check_application(app_file)

        assert len(results) == 1
        assert results[0]["name"] == "prometheus"

    def test_accepts_directory_path(self, fixtures_dir):
        with patch.object(app, "get_latest_chart_version", return_value="15.2.1"):
            all_results = []
            for yaml_file in fixtures_dir.glob("*.yaml"):
                results = app.check_application(yaml_file)
                all_results.extend(results)

        assert len(all_results) >= 1


class TestUpdateApplication:
    def test_update_single_source(self, fixtures_dir, tmp_path):
        source_file = fixtures_dir / "app-single-source.yaml"
        test_file = tmp_path / "test-app.yaml"
        test_file.write_text(source_file.read_text())

        success = app.update_application(test_file, "15.2.1", "source", 0)
        assert success is True

        with patch.object(app, "get_latest_chart_version", return_value="15.2.1"):
            results = app.check_application(test_file)
            assert len(results) == 1
            assert results[0]["current"] == "15.2.1"

    def test_update_multi_source(self, fixtures_dir, tmp_path):
        source_file = fixtures_dir / "app-multi-source.yaml"
        test_file = tmp_path / "test-app.yaml"
        test_file.write_text(source_file.read_text())

        success = app.update_application(test_file, "7.0.0", "sources", 0)
        assert success is True

        with patch.object(app, "get_latest_chart_version", return_value="7.0.0"):
            results = app.check_application(test_file)
            assert len(results) == 1
            assert results[0]["current"] == "7.0.0"

    def test_update_preserves_yaml_structure(self, fixtures_dir, tmp_path):
        source_file = fixtures_dir / "app-single-source.yaml"
        test_file = tmp_path / "test-app.yaml"
        original_content = source_file.read_text()
        test_file.write_text(original_content)

        app.update_application(test_file, "15.2.1", "source", 0)

        updated_content = test_file.read_text()
        assert "targetRevision: 15.2.1" in updated_content
        assert "prometheus" in updated_content
        assert "argocd" in updated_content

    def test_update_specific_source_in_multi_helm(self, fixtures_dir, tmp_path):
        source_file = fixtures_dir / "app-multi-helm-source.yaml"
        test_file = tmp_path / "test-app.yaml"
        test_file.write_text(source_file.read_text())

        success = app.update_application(test_file, "15.2.1", "sources", 0)
        assert success is True

        def mock_get_version(repo_url, chart_name, use_cache=True):
            if chart_name == "prometheus":
                return "15.2.1"
            elif chart_name == "grafana":
                return "6.50.0"
            return None

        with patch.object(app, "get_latest_chart_version", side_effect=mock_get_version):
            results = app.check_application(test_file)
            assert len(results) == 2
            assert results[0]["current"] == "15.2.1"
            assert results[1]["current"] == "6.50.0"
