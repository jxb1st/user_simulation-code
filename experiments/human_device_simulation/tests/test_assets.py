import hashlib

import pytest

from device_video import assets


def _registry(tmp_path, content=b"hello"):
    f = tmp_path / "raw" / "pack.zip"
    f.parent.mkdir(exist_ok=True)
    f.write_bytes(content)
    return {"assets": [{"id": "pack", "files": [{"path": "pack.zip", "sha256": hashlib.sha256(b"hello").hexdigest()}],
                        "source": "https://example.org", "author": "x", "version": "1", "license": "CC0-1.0",
                        "license_file": "assets/licenses/CC0-1.0.txt", "retrieved": "2026-10-05",
                        "native_format": "zip", "publication_video": "allowed", "redistribution_source": "allowed",
                        "attribution": "none required"}]}


def test_verify_checksums_ok(tmp_path):
    rows = assets.verify_checksums(_registry(tmp_path), tmp_path / "raw")
    expected = hashlib.sha256(b"hello").hexdigest()
    assert rows == [{"id": "pack", "path": "pack.zip", "expected": expected, "actual": expected, "ok": True}]


def test_audit_detects_checksum_mismatch(tmp_path):
    reg = _registry(tmp_path)
    (tmp_path / "raw" / "pack.zip").write_bytes(b"tampered")
    rows = assets.verify_checksums(reg, tmp_path / "raw")
    assert rows[0]["ok"] is False and rows[0]["actual"] != rows[0]["expected"]
    md = assets.write_audit(reg, rows, tmp_path / "audit.md")
    assert "MISMATCH" in md.read_text()


def test_verify_reports_missing_file(tmp_path):
    reg = _registry(tmp_path)
    (tmp_path / "raw" / "pack.zip").unlink()
    rows = assets.verify_checksums(reg, tmp_path / "raw")
    assert rows[0]["ok"] is False and rows[0]["actual"] == "missing"


def test_audit_requires_permission_fields(tmp_path):
    reg = _registry(tmp_path)
    del reg["assets"][0]["publication_video"]
    with pytest.raises(KeyError, match="publication_video"):
        assets.check_permissions(reg)


def test_audit_rejects_unknown_permission_value(tmp_path):
    reg = _registry(tmp_path)
    reg["assets"][0]["redistribution_source"] = "probably fine"
    with pytest.raises(ValueError, match="redistribution_source"):
        assets.check_permissions(reg)


def test_blocked_asset_needs_no_files(tmp_path):
    reg = _registry(tmp_path)
    reg["assets"].append({"id": "gated", "status": "blocked", "source": "https://example.org/gated",
                          "publication_video": "unknown", "redistribution_source": "unknown"})
    assets.check_permissions(reg)
    rows = assets.verify_checksums(reg, tmp_path / "raw")
    assert [r["id"] for r in rows] == ["pack"]


def test_audit_includes_candidate_review(tmp_path):
    reg = _registry(tmp_path)
    reg["assets"][0]["candidate_review"] = "three candidates compared; pack chosen"
    rows = assets.verify_checksums(reg, tmp_path / "raw")
    md = assets.write_audit(reg, rows, tmp_path / "audit.md")
    assert "candidate_review: three candidates compared; pack chosen" in md.read_text()
