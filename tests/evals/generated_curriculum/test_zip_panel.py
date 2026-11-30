import hashlib
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from evals.generated_curriculum.run_zip_study import finish_run, prepare_fixed_panel
from plugins.mission_control.study_oracle_zip import build_archive, grade_manifest, members, reference_manifest


class FixedPanelTests(unittest.TestCase):
    def test_v8_panel_is_fresh_and_oracle_detects_wrong_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            generated = {"objective": "ZIP metadata", "curriculum": {"canary_evaluator": str(folder / "canary.py")}}
            spec = prepare_fixed_panel(folder, generated, native_canary=True, version=8)
            self.assertEqual(spec["development_case_ids"],
                             ["development-branch-v8", "development-unicode-v8"])
            self.assertEqual((spec["max_attempts"], spec["max_seconds"]), (3, 2400))
            self.assertTrue(spec["skill_admission"]["evaluation_only"])
            rows = json.loads(Path(spec["cases_file"]).read_text())
            canaries = json.loads(Path(spec["skill_admission"]["cases_file"]).read_text())
            self.assertEqual((len(rows), len(canaries)), (6, 3))
            self.assertEqual(len({row["case_id"] for row in rows + canaries}), 9)
            old_names = {member["name"] for version in (1, 2, 3, 4, 5, 6, 7)
                         for suffix in ("panel", "canary")
                         for row in json.loads(Path(__file__).parents[3].joinpath(
                             f"evals/generated_curriculum/zip_metadata_{suffix}_v{version}.json").read_text())
                         for member in row["members"]}
            names = [member["name"] for row in rows + canaries for member in row["members"]]
            self.assertFalse(old_names.intersection(names))
            self.assertEqual(len(names), len(set(names)))
            for index, row in enumerate(rows + canaries):
                archive = build_archive(folder / f"v8-{index}.zip", members({"members": row["members"]}))
                truth = reference_manifest(archive)
                self.assertEqual(grade_manifest(truth, truth), 1)
                wrong = {**truth, "total_file_bytes": truth["total_file_bytes"] + 1}
                self.assertEqual(grade_manifest(wrong, truth), 0)

    def test_v7_panel_is_fresh_and_oracle_detects_type_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            generated = {"objective": "ZIP metadata", "curriculum": {"canary_evaluator": str(folder / "canary.py")}}
            spec = prepare_fixed_panel(folder, generated, native_canary=True, version=7)
            self.assertEqual(spec["development_case_ids"],
                             ["development-nesting-v7", "development-bytes-v7"])
            self.assertEqual((spec["max_attempts"], spec["max_seconds"]), (3, 2400))
            self.assertTrue(spec["skill_admission"]["evaluation_only"])
            rows = json.loads(Path(spec["cases_file"]).read_text())
            canaries = json.loads(Path(spec["skill_admission"]["cases_file"]).read_text())
            self.assertEqual((len(rows), len(canaries)), (6, 3))
            self.assertEqual(len({row["case_id"] for row in rows + canaries}), 9)
            old_names = {member["name"] for version in (1, 2, 3, 4, 5, 6)
                         for suffix in ("panel", "canary")
                         for row in json.loads(Path(__file__).parents[3].joinpath(
                             f"evals/generated_curriculum/zip_metadata_{suffix}_v{version}.json").read_text())
                         for member in row["members"]}
            names = [member["name"] for row in rows + canaries for member in row["members"]]
            self.assertFalse(old_names.intersection(names))
            self.assertEqual(len(names), len(set(names)))
            for index, row in enumerate(rows + canaries):
                archive = build_archive(folder / f"v7-{index}.zip", members({"members": row["members"]}))
                truth = reference_manifest(archive)
                self.assertEqual(grade_manifest(truth, truth), 1)
                wrong = {**truth, "files": [{"name": name} for name in truth["files"]] or ["invented"]}
                self.assertEqual(grade_manifest(wrong, truth), 0)

    def test_v6_panel_has_new_reserved_cases_and_rejects_wrong_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            generated = {"objective": "ZIP metadata", "curriculum": {"canary_evaluator": str(folder / "canary.py")}}
            spec = prepare_fixed_panel(folder, generated, native_canary=True, version=6)
            self.assertEqual(spec["development_case_ids"],
                             ["development-utf8-v6", "development-schema-v6"])
            self.assertTrue(spec["skill_admission"]["evaluation_only"])
            rows = json.loads(Path(spec["cases_file"]).read_text())
            canaries = json.loads(Path(spec["skill_admission"]["cases_file"]).read_text())
            self.assertEqual((len(rows), len(canaries)), (6, 3))
            self.assertEqual(len({row["case_id"] for row in rows + canaries}), 9)
            old_names = {member["name"] for version in (1, 2, 3, 4, 5)
                         for suffix in ("panel", "canary")
                         for row in json.loads(Path(__file__).parents[3].joinpath(
                             f"evals/generated_curriculum/zip_metadata_{suffix}_v{version}.json").read_text())
                         for member in row["members"]}
            names = [member["name"] for row in rows + canaries for member in row["members"]]
            self.assertFalse(old_names.intersection(names))
            self.assertEqual(len(names), len(set(names)))
            for index, row in enumerate(rows + canaries):
                archive = build_archive(folder / f"v6-{index}.zip", members({"members": row["members"]}))
                truth = reference_manifest(archive)
                self.assertEqual(grade_manifest(truth, truth), 1)
                wrong = {**truth, "files": [{"name": name} for name in truth["files"]] or ["invented"]}
                self.assertEqual(grade_manifest(wrong, truth), 0)

    def test_v5_cloud_panel_is_disjoint_and_oracle_distinguishes_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            generated = {"objective": "ZIP metadata", "curriculum": {"canary_evaluator": str(folder / "canary.py")}}
            spec = prepare_fixed_panel(folder, generated, native_canary=True, version=5)
            self.assertEqual(spec["development_case_ids"],
                             ["development-types-v5", "development-nested-v5"])
            self.assertTrue(spec["skill_admission"]["evaluation_only"])
            self.assertIn("array of literal ZipInfo.filename strings", spec["objective"])
            rows = json.loads(Path(spec["cases_file"]).read_text())
            canaries = json.loads(Path(spec["skill_admission"]["cases_file"]).read_text())
            self.assertEqual((len(rows), len(canaries)), (6, 3))
            self.assertEqual(len({row["case_id"] for row in rows + canaries}), 9)
            old_names = {member["name"] for version in (1, 2, 3, 4)
                         for suffix in ("panel", "canary")
                         for row in json.loads(Path(__file__).parents[3].joinpath(
                             f"evals/generated_curriculum/zip_metadata_{suffix}_v{version}.json").read_text())
                         for member in row["members"]}
            names = [member["name"] for row in rows + canaries for member in row["members"]]
            self.assertFalse(old_names.intersection(names))
            self.assertEqual(len(names), len(set(names)))
            for index, row in enumerate(rows + canaries):
                archive = build_archive(folder / f"v5-{index}.zip", members({"members": row["members"]}))
                truth = reference_manifest(archive)
                self.assertEqual(grade_manifest(truth, truth), 1)
                wrong_type = {**truth, "files": [{"name": name} for name in truth["files"]]}
                self.assertEqual(grade_manifest(wrong_type, truth), 0)

    def test_failed_job_sets_nonzero_runner_exit_after_writing_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for status, worker_exit, expected in (("completed", 0, 0), ("failed", 0, 1),
                                                  ("completed", 1, 1)):
                summary = {"status": status, "worker_exit": worker_exit}
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(finish_run(folder, summary), expected)
                self.assertEqual(json.loads((folder / "summary.json").read_text()), summary)

    def test_v4_panel_is_frozen_independent_and_evaluation_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            generated = {"objective": "ZIP metadata", "curriculum": {"canary_evaluator": str(folder / "canary.py")}}
            spec = prepare_fixed_panel(folder, generated, native_canary=True, version=4)
            transfer = Path(spec["cases_file"]).read_bytes()
            canary = Path(spec["skill_admission"]["cases_file"]).read_bytes()
            self.assertEqual(hashlib.sha256(transfer).hexdigest(),
                             "ab262c515cb3aa2b8773fc9d3854c1dfe7ad8053238af897b3d340089955c17c")
            self.assertEqual(hashlib.sha256(canary).hexdigest(),
                             "1e1eceeb8937b62acb450e4d483a11ed6b50d593236d494448d01e2f32ba7976")
            self.assertEqual(spec["development_case_ids"],
                             ["development-literal-v4", "development-bytes-v4"])
            self.assertIn("literal ZipInfo.filename", spec["objective"])
            self.assertIn("read manifest.json as JSON", spec["objective"])
            self.assertTrue(spec["skill_admission"]["evaluation_only"])
            rows, canaries = json.loads(transfer), json.loads(canary)
            self.assertEqual((len(rows), len(canaries)), (6, 3))
            self.assertEqual(len({row["case_id"] for row in rows + canaries}), 9)
            old_names = {member["name"] for version in (1, 2, 3)
                         for suffix in ("panel", "canary")
                         for row in json.loads(Path(__file__).parents[3].joinpath(
                             f"evals/generated_curriculum/zip_metadata_{suffix}_v{version}.json").read_text())
                         for member in row["members"]}
            names = [member["name"] for row in rows + canaries for member in row["members"]]
            self.assertFalse(old_names.intersection(names))
            self.assertEqual(len(names), len(set(names)))
            for row in rows + canaries:
                archive = build_archive(folder / "v4.zip", members({"members": row["members"]}))
                truth = reference_manifest(archive)
                self.assertEqual(grade_manifest(truth, truth), 1)
                prefixed = {**truth, "files": ["zipfile://" + name for name in truth["files"]]}
                self.assertEqual(grade_manifest(prefixed, truth), 0)
                if row["case_id"] in spec["development_case_ids"]:
                    self.assertNotEqual(truth["files"], [m["name"] for m in row["members"]
                                                            if not m["name"].endswith("/")])

    def test_v3_filename_panel_is_frozen_disjoint_and_evaluation_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            generated = {"objective": "ZIP metadata", "curriculum": {"canary_evaluator": str(folder / "canary.py")}}
            spec = prepare_fixed_panel(folder, generated, native_canary=True, version=3)
            transfer = Path(spec["cases_file"]).read_bytes()
            canary = Path(spec["skill_admission"]["cases_file"]).read_bytes()
            self.assertEqual(hashlib.sha256(transfer).hexdigest(),
                             "d86691300da940684f806b14d85dd5a1d1c21cb9bc45f3ca078c80762fb21ca9")
            self.assertEqual(hashlib.sha256(canary).hexdigest(),
                             "756f75018caf7f2e8c458f97aabdc380bcdb05a4dd277e69d77deb92f5ebd94a")
            self.assertEqual(spec["development_case_ids"],
                             ["development-filename-v3", "development-order-v3"])
            self.assertIn("literal ZipInfo.filename", spec["objective"])
            self.assertIn("do not prepend zipfile://", spec["objective"])
            self.assertTrue(spec["skill_admission"]["evaluation_only"])
            rows, canaries = json.loads(transfer), json.loads(canary)
            self.assertEqual(len(rows), 6)
            self.assertEqual(len(canaries), 3)
            self.assertEqual(len({row["case_id"] for row in rows + canaries}), 9)
            old_names = {member["name"] for version in (1, 2)
                         for suffix in ("panel", "canary")
                         for row in json.loads(Path(__file__).parents[3].joinpath(
                             f"evals/generated_curriculum/zip_metadata_{suffix}_v{version}.json").read_text())
                         for member in row["members"]}
            names = [member["name"] for row in rows + canaries for member in row["members"]]
            self.assertFalse(old_names.intersection(names))
            self.assertEqual(len(names), len(set(names)))
            for row in rows + canaries:
                archive = build_archive(folder / "v3.zip", members({"members": row["members"]}))
                truth = reference_manifest(archive)
                self.assertEqual(grade_manifest(truth, truth), 1)
                prefixed = {**truth, "files": ["zipfile://" + name for name in truth["files"]]}
                self.assertEqual(grade_manifest(prefixed, truth), 0)
                if row["case_id"] in spec["development_case_ids"]:
                    self.assertNotEqual(truth["files"], [m["name"] for m in row["members"]
                                                            if not m["name"].endswith("/")])

    def test_v2_cases_are_new_frozen_and_development_exposes_output_invariants(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            generated = {"objective": "ZIP metadata", "curriculum": {"canary_evaluator": str(folder / "canary.py")}}
            spec = prepare_fixed_panel(folder, generated, native_canary=True, version=2)
            transfer = Path(spec["cases_file"]).read_bytes()
            canary = Path(spec["skill_admission"]["cases_file"]).read_bytes()
            self.assertEqual(hashlib.sha256(transfer).hexdigest(),
                             "6e171ffed60ac0138fd7e6380e782dc54b2619befd87611b060d71b478ae3f23")
            self.assertEqual(hashlib.sha256(canary).hexdigest(),
                             "1313bc32f9246a8fc44a9265a642bde4db84f81c3ba8ff325222460306306ac9")
            self.assertEqual(spec["development_case_ids"], ["development-schema-v2", "development-order-v2"])
            self.assertEqual(spec["procedure_contract"]["output_fields"],
                             ["files", "total_file_bytes", "directory_count"])
            self.assertTrue(spec["skill_admission"]["evaluation_only"])
            rows, canaries = json.loads(transfer), json.loads(canary)
            old = json.loads(Path(__file__).parents[3].joinpath(
                "evals/generated_curriculum/zip_metadata_panel_v1.json").read_text())
            old += json.loads(Path(__file__).parents[3].joinpath(
                "evals/generated_curriculum/zip_metadata_canary_v1.json").read_text())
            old_names = {m["name"] for row in old for m in row["members"]}
            new_names = {m["name"] for row in rows + canaries for m in row["members"]}
            self.assertFalse(old_names & new_names)
            self.assertEqual(len({row["case_id"] for row in rows + canaries}), 9)
            for row in rows + canaries:
                archive = build_archive(folder / "v2.zip", members({"members": row["members"]}))
                truth = reference_manifest(archive)
                self.assertEqual(grade_manifest(truth, truth), 1)
                if row["case_id"] in spec["development_case_ids"]:
                    self.assertNotEqual(truth["files"], [m["name"] for m in row["members"]
                                                            if not m["name"].endswith("/")])
                    self.assertEqual(grade_manifest({**truth, "files": list(reversed(truth["files"]))}, truth), 0)
                    self.assertEqual(grade_manifest({"sorted_paths": truth["files"],
                                                     "total_file_bytes": truth["total_file_bytes"],
                                                     "directory_count": truth["directory_count"]}, truth), 0)

    def test_native_canary_is_frozen_disjoint_and_evaluation_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            generated = {"objective": "ZIP metadata", "curriculum": {"canary_evaluator": str(folder / "canary.py")}}
            spec = prepare_fixed_panel(folder, generated, native_canary=True)
            admission = spec["skill_admission"]
            self.assertTrue(admission["evaluation_only"])
            self.assertEqual(admission["minimum_score"], 1)
            self.assertGreater(admission["minimum_gain"], 0)
            self.assertEqual(admission["evaluator"], generated["curriculum"]["canary_evaluator"])
            raw = Path(admission["cases_file"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),
                             "7fe94f275d6a717fd906fdf51c99f2e134e7b60b874ecdbc828d419eee8cce08")
            transfer = json.loads(Path(spec["cases_file"]).read_text())
            canaries = json.loads(raw)
            self.assertEqual(len(canaries), 3)
            self.assertFalse({c["case_id"] for c in transfer} & {c["case_id"] for c in canaries})
            public = json.dumps({k: v for k, v in spec.items() if k not in {"cases_file", "skill_admission"}})
            for case in canaries:
                for member in case["members"]:
                    self.assertNotIn(member["name"], public)
                archive = build_archive(folder / "canary.zip", members({"members": case["members"]}))
                self.assertEqual(len(reference_manifest(archive)["files"]),
                                 sum(not m["name"].endswith("/") for m in case["members"]))

    def test_archive_truth_and_reserved_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            original = {"objective": "ZIP metadata", "curriculum": {"opaque": True}}
            spec = prepare_fixed_panel(folder, original)
            self.assertEqual(original["curriculum"], {"opaque": True})
            self.assertNotIn("curriculum", spec)
            self.assertEqual(spec["development_case_ids"], ["development"])
            self.assertEqual(spec["minimum_candidate_score"], 1)
            self.assertNotIn("skill_admission", spec)
            frozen = Path(spec["cases_file"]).read_bytes()
            self.assertEqual(hashlib.sha256(frozen).hexdigest(),
                             "539ce700c7186dac5e3916d7932b07c0a74173c5f10759a0f81016f6a773620f")
            rows = json.loads(frozen)
            self.assertEqual(len({r["case_id"] for r in rows}), 5)
            development, *reserved = rows
            self.assertEqual(development["case_id"], "development")
            public = json.dumps({k: v for k, v in spec.items() if k != "cases_file"}) + str(development)
            truths = []
            for row in reserved:
                for member in row["members"]:
                    self.assertNotIn(member["name"], public)
                archive = build_archive(folder / "sample.zip", members({"members": row["members"]}))
                result = reference_manifest(archive)
                truths.append((len(result["files"]), result["directory_count"], result["total_file_bytes"]))
            self.assertEqual(truths, [(3, 0, 13), (2, 2, 7), (0, 0, 0), (3, 1, 12)])
