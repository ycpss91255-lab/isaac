import hashlib
import sys
from pathlib import Path
from unittest import mock

import pytest

_TEST_DIR = Path(__file__).resolve().parents[2]
if str(_TEST_DIR) not in sys.path:
    sys.path.insert(0, str(_TEST_DIR))

import test_assets  # noqa: E402

pytestmark = pytest.mark.core


class TestAssetPinning:

    def test_jetbot_url_is_pinned(self):
        info = test_assets.ASSETS["jetbot"]
        assert "omniverse-content-production" in info["url"]
        assert info["url"].endswith(".usd")

    def test_jetbot_url_contains_version_segment(self):
        info = test_assets.ASSETS["jetbot"]
        assert "/4.2/" in info["url"] or "/4.5/" in info["url"]

    def test_jetbot_sha256_is_pinned(self):
        info = test_assets.ASSETS["jetbot"]
        assert "sha256" in info
        assert len(info["sha256"]) == 64

    def test_registry_is_not_empty(self):
        assert len(test_assets.ASSETS) >= 1


class TestCubeAsset:

    def test_cube_is_pinned_on_the_same_bucket_and_version(self):
        info = test_assets.ASSETS["nvidia_cube"]
        assert "omniverse-content-production" in info["url"]
        assert "/4.2/" in info["url"]
        assert info["url"].endswith("/Props/Blocks/nvidia_cube.usd")
        assert info["filename"] == "nvidia_cube.usd"

    def test_cube_sha256_is_pinned(self):
        digest = test_assets.ASSETS["nvidia_cube"]["sha256"]
        assert len(digest) == 64
        int(digest, 16)


class TestAdapterGpuTestUsesHelper:

    _PYTEST_DIR = Path(__file__).resolve().parents[2] / "integration" / "pytest"

    def test_adapter_fetches_test_assets(self):
        test_text = (self._PYTEST_DIR / "test_build_scene_adapter.py").read_text()
        assert "fetch_test_asset" in test_text


class TestCacheBehaviour:

    def test_interrupted_download_retries_without_leaving_files(self, tmp_path):
        def interrupted(url, dest):
            dest.write_bytes(b"partial")
            raise OSError("connection lost")

        with mock.patch.object(test_assets, "_download", side_effect=interrupted) as download:
            for attempt in (1, 2):
                with pytest.raises(RuntimeError, match="connection lost"):
                    test_assets.fetch_test_asset("jetbot", cache_dir=tmp_path)
                assert download.call_count == attempt
                assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize("replacement", [b"valid", b"still corrupt"])
    def test_corrupt_cache_is_replaced_only_after_verification(self, tmp_path, monkeypatch, replacement):
        info = test_assets.ASSETS["jetbot"]
        monkeypatch.setitem(info, "sha256", hashlib.sha256(b"valid").hexdigest())
        cached_file = tmp_path / info["filename"]
        cached_file.write_bytes(b"corrupt")

        def download(url, dest):
            assert not cached_file.exists()
            assert dest.parent == tmp_path
            assert dest.suffix == ".part"
            dest.write_bytes(replacement)

        with mock.patch.object(test_assets, "_download", side_effect=download) as fetch:
            if replacement == b"valid":
                assert test_assets.fetch_test_asset("jetbot", cache_dir=tmp_path) == cached_file
                assert cached_file.read_bytes() == replacement
                assert list(tmp_path.iterdir()) == [cached_file]
            else:
                with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
                    test_assets.fetch_test_asset("jetbot", cache_dir=tmp_path)
                assert list(tmp_path.iterdir()) == []
            fetch.assert_called_once()

    def test_cache_hit_skips_download(self, tmp_path):
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        cached_file = cache_dir / "jetbot.usd"
        cached_file.write_bytes(b"fake-usd-content")

        with mock.patch.object(
            test_assets, "_download", side_effect=AssertionError("must not download")
        ):
            result = test_assets.fetch_test_asset(
                "jetbot", cache_dir=cache_dir, verify=False,
            )

        assert result == cached_file
        assert result.exists()

    def test_download_called_on_cache_miss(self, tmp_path):
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()

        downloaded = []

        def fake_download(url, dest):
            downloaded.append(url)
            dest.write_bytes(b"fake-usd")

        with mock.patch.object(test_assets, "_download", side_effect=fake_download):
            result = test_assets.fetch_test_asset(
                "jetbot", cache_dir=cache_dir, verify=False,
            )

        assert len(downloaded) == 1
        assert result.exists()

    def test_returns_path_object(self, tmp_path):
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        cached_file = cache_dir / "jetbot.usd"
        cached_file.write_bytes(b"fake")

        result = test_assets.fetch_test_asset(
            "jetbot", cache_dir=cache_dir, verify=False,
        )
        assert isinstance(result, Path)


class TestOfflineError:

    def test_offline_empty_cache_raises(self, tmp_path):
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()

        with mock.patch.object(
            test_assets,
            "_download",
            side_effect=ConnectionError("simulated network failure"),
        ):
            with pytest.raises(RuntimeError, match="jetbot"):
                test_assets.fetch_test_asset(
                    "jetbot", cache_dir=cache_dir, verify=False,
                )

    def test_unknown_asset_name_raises(self, tmp_path):
        with pytest.raises(KeyError, match="no_such_asset"):
            test_assets.fetch_test_asset(
                "no_such_asset", cache_dir=tmp_path,
            )
