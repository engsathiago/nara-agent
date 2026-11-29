import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from evals.generated_curriculum.run_zip_study import prepare_fixed_panel
from plugins.mission_control.study_oracle_zip import build_archive, members, reference_manifest


class FixedPanelTests(unittest.TestCase):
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
