"""Shared measure record validation tests (stdlib only, SIMULATION)."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.measure_record import (
    validate_measure_record,
    apply_measure_defaults,
    scan_forbidden,
    MEASURE_FIELDS,
    MEASURE_NETWORK_FIELDS,
    MEASURE_KILL_FIELDS,
    VALID_SCENARIOS,
    VALID_CANDIDATES,
    VALID_RUNS,
)


def valid_base_record(scenario="M3", candidate="mtls-tcp", run=1):
    """Create a valid base record for a scenario."""
    record = {
        "cell": "LAB-AND-01",
        "model": "Pixel 8",
        "oem": "Google",
        "os_build": "AP1A.240405.002",
        "wasl_commit": "abc123",
        "scenario": scenario,
        "run": run,
        "candidate": candidate,
        "verdict": "NOT VERIFIED",
        "duration_s": 1.5,
        "bytes_total": 1024 * 1024,
        "segments_sent_total": 100,
        "segments_verified": 100,
        "resent_verified": 0,
        "resume_first_chunk_s": 0.1,
        "resume_complete_s": 0.5,
        "discovery_s": 0.3,
        "cpu_pct": 12.5,
        "cpu_source": "sim",
        "ram_peak": 32 * 1024 * 1024,
        "ram_source": "sim",
        "pct_start": 85.0,
        "pct_end": 84.5,
        "pct_per_gib": 0.5,
        "mah_per_gib": 10.0,
        "temp_start_c": 35.0,
        "temp_end_c": 36.0,
        "segment_delay_ms": 0,
    }
    if scenario == "M2":
        record["kill_proof"] = {"done_bytes_at_kill": 512 * 1024, "total_bytes": 1024 * 1024}
    return record


class TestScanForbidden(unittest.TestCase):
    def test_forbidden_exact_key(self):
        record = {"cell": "TEST", "peer_fp": "abc"}
        hit = scan_forbidden(record)
        assert hit == "peer_fp"

    def test_forbidden_key_part(self):
        record = {"cell": "TEST", "secret_key": "abc"}
        hit = scan_forbidden(record)
        assert hit == "secret_key"

    def test_forbidden_in_nested(self):
        record = {"cell": "TEST", "network": {"secret_path": "abc"}}
        hit = scan_forbidden(record)
        assert hit == "secret_path"

    def test_64_hex_fingerprint_in_string(self):
        record = {"cell": "TEST", "note": "a" * 64}
        hit = scan_forbidden(record)
        assert hit == "<value>"

    def test_private_key_in_string(self):
        record = {"cell": "TEST", "note": "PRIVATE KEY"}
        hit = scan_forbidden(record)
        assert hit == "<value>"

    def test_clean_record(self):
        record = valid_base_record()
        hit = scan_forbidden(record)
        assert hit is None


class TestValidateMeasureRecord(unittest.TestCase):
    def test_valid_m3(self):
        record = valid_base_record("M3")
        ok, err, field = validate_measure_record(record)
        assert ok is True
        assert err is None

    def test_valid_m1(self):
        record = valid_base_record("M1")
        ok, err, field = validate_measure_record(record)
        assert ok is True

    def test_valid_m4(self):
        record = valid_base_record("M4")
        ok, err, field = validate_measure_record(record)
        assert ok is True

    def test_valid_m2(self):
        record = valid_base_record("M2")
        ok, err, field = validate_measure_record(record)
        assert ok is True

    def test_invalid_scenario(self):
        record = valid_base_record("M5")
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_invalid_measure_scenario"

    def test_invalid_candidate(self):
        record = valid_base_record()
        record["candidate"] = "invalid"
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_invalid_measure_candidate"

    def test_invalid_run(self):
        record = valid_base_record()
        record["run"] = 4
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_invalid_measure_run"

    def test_unknown_field(self):
        record = valid_base_record()
        record["unknown_field"] = "value"
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_unknown_field"

    def test_forbidden_field(self):
        record = valid_base_record()
        record["peer_fp"] = "abc"
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_forbidden_field"

    def test_unknown_network_field(self):
        record = valid_base_record()
        record["network"] = {"ap": "test", "unknown": "value"}
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_unknown_network_field"

    def test_unknown_kill_field(self):
        record = valid_base_record("M2")
        record["kill_proof"] = {"done_bytes_at_kill": 100, "total_bytes": 200, "extra": "value"}
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_unknown_kill_proof_field"

    def test_m2_missing_kill_proof(self):
        record = valid_base_record("M2")
        del record["kill_proof"]
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"
        assert field == "kill_proof"

    def test_m2_kill_proof_not_dict(self):
        record = valid_base_record("M2")
        record["kill_proof"] = "not_a_dict"
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_measure_kill_proof_not_object"

    def test_m2_done_bytes_not_int(self):
        record = valid_base_record("M2")
        record["kill_proof"]["done_bytes_at_kill"] = "not_int"
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m2_done_bytes_is_bool(self):
        record = valid_base_record("M2")
        record["kill_proof"]["done_bytes_at_kill"] = True
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m2_done_ge_total(self):
        record = valid_base_record("M2")
        record["kill_proof"]["done_bytes_at_kill"] = 1024 * 1024
        record["kill_proof"]["total_bytes"] = 1024 * 1024
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m2_done_negative(self):
        record = valid_base_record("M2")
        record["kill_proof"]["done_bytes_at_kill"] = -1
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m1_missing_cpu_pct(self):
        record = valid_base_record("M1")
        del record["cpu_pct"]
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"
        assert field == "cpu_pct"

    def test_m1_cpu_pct_is_bool(self):
        record = valid_base_record("M1")
        record["cpu_pct"] = True
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m1_missing_cpu_source(self):
        record = valid_base_record("M1")
        del record["cpu_source"]
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m1_cpu_source_empty(self):
        record = valid_base_record("M1")
        record["cpu_source"] = ""
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m1_missing_ram_peak(self):
        record = valid_base_record("M1")
        del record["ram_peak"]
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m1_ram_peak_is_bool(self):
        record = valid_base_record("M1")
        record["ram_peak"] = False
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m1_missing_ram_source(self):
        record = valid_base_record("M1")
        del record["ram_source"]
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m1_ram_source_empty(self):
        record = valid_base_record("M1")
        record["ram_source"] = ""
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"

    def test_m4_same_as_m1(self):
        """M4 has same completeness requirements as M1."""
        record = valid_base_record("M4")
        del record["cpu_pct"]
        ok, err, field = validate_measure_record(record)
        assert ok is False
        assert err == "measure_record_incomplete_measure_fields"


class TestApplyMeasureDefaults(unittest.TestCase):
    def test_adds_transport_baseline(self):
        record = valid_base_record("M3")
        result = apply_measure_defaults(record, "mtls-tcp", None)
        assert result["transport_baseline"] == "mTLS/TCP"

    def test_candidate_implemented_true_for_mtls(self):
        record = valid_base_record("M3")
        result = apply_measure_defaults(record, "mtls-tcp", None)
        assert result["candidate_implemented"] is True

    def test_candidate_implemented_false_for_others(self):
        record = valid_base_record("M3")
        for cand in ("quinn", "iroh", "off"):
            result = apply_measure_defaults(record, cand, None)
            assert result["candidate_implemented"] is False

    def test_merges_job_counters(self):
        record = valid_base_record("M3")
        counters = {"bytes_total": 2048, "segments_sent_total": 200}
        result = apply_measure_defaults(record, "mtls-tcp", counters)
        assert result["bytes_total"] == 2048
        assert result["segments_sent_total"] == 200

    def test_removes_job_id(self):
        record = valid_base_record("M3")
        record["job_id"] = "job123"
        result = apply_measure_defaults(record, "mtls-tcp", None)
        assert "job_id" not in result

    def test_sets_default_verdict(self):
        record = valid_base_record("M3")
        del record["verdict"]
        result = apply_measure_defaults(record, "mtls-tcp", None)
        assert result["verdict"] == "NOT VERIFIED"

    def test_preserves_existing_verdict(self):
        record = valid_base_record("M3")
        record["verdict"] = "MEASURED"
        result = apply_measure_defaults(record, "mtls-tcp", None)
        assert result["verdict"] == "MEASURED"


if __name__ == "__main__":
    import unittest
    unittest.main()