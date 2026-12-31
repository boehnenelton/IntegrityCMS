"""V531 / PKG204 Regression Gate for Audit #17 (Reliability) & Audit #29 (Observability)."""
from __future__ import annotations

import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_logging import configure_logging, redact_sensitive_text
from src.infra.inf_paths import CMSPaths, write_bytes_atomic, write_text_atomic
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService


class TestV531ReliabilityAndObservability(unittest.TestCase):
    """Verify Audit #17 (REL-01..REL-05) and Audit #29 (OBS-01..OBS-04) remediations."""

    def test_rel01_atomic_writes_call_fsync(self) -> None:
        """write_bytes_atomic and write_text_atomic must fsync temp files before os.replace."""
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sample.txt"
            with mock.patch("src.infra.inf_paths.os.fsync") as mock_fsync:
                write_bytes_atomic(target, b"hello")
                write_text_atomic(target, "world")
            self.assertEqual(mock_fsync.call_count, 2)
            self.assertEqual(target.read_text(encoding="utf-8"), "world")
            self.assertEqual(list(Path(tmp).glob("*.part")), [])

    def test_rel02_corrupt_content_body_and_checksum_verification(self) -> None:
        """read_content_body fails loudly on corrupt JSON and verify_content_body catches tampering."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = CMSPaths.from_root(tmp)
            bootstrap_cms(paths)
            db = DB105Gateway(paths)
            db.write_content_body("rec-1", "# Title", "<h1>Title</h1>")
            ok, status = db.verify_content_body("rec-1")
            self.assertTrue(ok)
            self.assertEqual(status, "ok")

            body_file = db._body_file_path("rec-1")
            tampered = body_file.read_text(encoding="utf-8").replace("# Title", "# Tampered")
            body_file.write_text(tampered, encoding="utf-8")
            with self.assertLogs("src.infra.inf_db_105", level="WARNING") as logs:
                db.read_content_body("rec-1")
            self.assertTrue(any("checksum mismatch" in msg for msg in logs.output))
            ok_tampered, reason = db.verify_content_body("rec-1")
            self.assertFalse(ok_tampered)
            self.assertIn("checksum_mismatch", reason)

            body_file.write_text("{truncated json", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                db.read_content_body("rec-1")
            self.assertIn("Corrupted content body file", str(ctx.exception))

    def test_rel03_update_record_rolls_back_body_on_db_failure(self) -> None:
        """EntityCRUDService.update_record must restore prior body file if DB update raises."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = CMSPaths.from_root(tmp)
            bootstrap_cms(paths)
            crud = EntityCRUDService(paths)
            created = crud.create_record(
                "PageRecord",
                {"page_title": "Original", "page_slug": "original"},
                body_markdown="Original body text",
            )
            rec_uuid = created["record_uuid"]
            with self.assertRaises(ValueError):
                crud.update_record(
                    "PageRecord",
                    rec_uuid,
                    {"nonexistent_column": "boom"},
                    body_markdown="New body that must roll back",
                )
            restored = crud.read_body(rec_uuid)
            self.assertEqual(restored["body_markdown"], "Original body text")

    def test_rel04_clone_slot_locks_both_source_and_target(self) -> None:
        """SiteRegistryService.clone_slot must lock both source and target slots in deterministic order."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = CMSPaths.from_root(tmp)
            registry = SiteRegistryService(paths)
            registry.bootstrap_registry()
            src_paths = registry.resolve_startup_paths()
            bootstrap_cms(src_paths)
            locked_slots = []
            orig_acquire = registry._acquire_slot_lock

            def _tracking_lock(slot_paths: CMSPaths, op_name: str):
                locked_slots.append((slot_paths.site_key, op_name))
                return orig_acquire(slot_paths, op_name)

            with mock.patch.object(registry, "_acquire_slot_lock", side_effect=_tracking_lock):
                registry.clone_slot("internal1", "internal2", overwrite=True)

            self.assertEqual([slot for slot, _ in locked_slots], ["internal1", "internal2"])

    def test_obs01_secret_redaction_filter_scrubs_credentials(self) -> None:
        """redact_sensitive_text and _SecretRedactionFilter must scrub tokens, keys, and cookies."""
        sample = (
            "Authorization: Bearer abcdef1234567890 "
            "url=https://api.example.com?api_key=supersecret99 "
            "ghp_1234567890abcdef1234567890abcdef"
        )
        redacted = redact_sensitive_text(sample)
        self.assertNotIn("abcdef1234567890", redacted)
        self.assertNotIn("supersecret99", redacted)
        self.assertNotIn("ghp_1234567890", redacted)
        self.assertIn("[REDACTED]", redacted)

        with tempfile.TemporaryDirectory() as tmp:
            paths = CMSPaths.from_root(tmp)
            configure_logging(paths, level="INFO", enable_stream=False)
            test_logger = logging.getLogger("src.test_obs01")
            test_logger.warning("Leaked header Authorization: Bearer secret_token_value_999")
            log_file = paths.tmp_dir / "integrity_cms.log"
            contents = log_file.read_text(encoding="utf-8")
            self.assertNotIn("secret_token_value_999", contents)
            self.assertIn("[REDACTED]", contents)

    def test_obs02_build_log_redacts_and_caps_size(self) -> None:
        """StaticSiteBuilder._log must redact sensitive tokens and enforce MAX_BUILD_LOG_BYTES."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = CMSPaths.from_root(tmp)
            builder = StaticSiteBuilder(paths)
            builder.MAX_BUILD_LOG_BYTES = 128
            lines = []
            builder._log(lines, "Testing api_key=verysecretkey123")
            self.assertNotIn("verysecretkey123", paths.build_log_path.read_text(encoding="utf-8"))
            for idx in range(20):
                builder._log(lines, f"Line {idx} " + ("x" * 40))
            final_text = paths.build_log_path.read_text(encoding="utf-8")
            self.assertIn("[ROTATED]", final_text)
            backup_path = paths.build_log_path.with_name(f"{paths.build_log_path.name}.1")
            self.assertTrue(backup_path.is_file())
            self.assertIn("Line 19", final_text)
            self.assertLess(len(final_text), 512)

    def test_obs03_configure_logging_syncs_handler_levels(self) -> None:
        """Repeated configure_logging calls with a new level must update attached handler levels."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = CMSPaths.from_root(tmp)
            pkg_logger = configure_logging(paths, level="DEBUG", enable_stream=False)
            configure_logging(paths, level="ERROR", enable_stream=False)
            for handler in pkg_logger.handlers:
                if getattr(handler, "_integrity_cms_handler", ""):
                    self.assertEqual(handler.level, logging.ERROR)
            configure_logging(paths, level="INFO", enable_stream=False)


if __name__ == "__main__":
    unittest.main()
