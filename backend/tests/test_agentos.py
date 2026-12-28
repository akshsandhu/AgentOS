import hashlib
import os
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from agentos.main import create_app
from agentos.tools import profile_csv, retrieve
from agentos.workflow import ENGINE


EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


class AgentOSTest(unittest.TestCase):

    def setUp(self):

        self.tmp = tempfile.TemporaryDirectory()

        self.env = patch.dict(
            os.environ,
            {
                "AGENTOS_LLM_BASE_URL": "",
                "AGENTOS_LLM_API_KEY": "",
                "AGENTOS_LLM_MODEL": ""
            }
        )

        self.env.start()

        self.client = TestClient(
            create_app(self.tmp.name)
        )

        self.client.__enter__()

    def tearDown(self):

        self.client.__exit__(None, None, None)

        self.env.stop()

        self.tmp.cleanup()

    def test_csv_profile(self):

        p = profile_csv(
            "sales.csv",
            (EXAMPLES / "sales.csv").read_text()
        )

        self.assertEqual(
            p["rows"],
            10
        )

        self.assertEqual(
            p["duplicate_rows"],
            1
        )

        amount = next(
            f for f in p["fields"]
            if f["name"] == "amount"
        )

        self.assertEqual(amount["missing"], 1)

        self.assertEqual(amount["max"], 999)

    def test_retrieval(self):

        result = retrieve(
            "missing amount",
            [
                (
                    {"name": "policy.md"},
                    "Review missing amounts."
                )
            ]
        )

        self.assertEqual(
            result[0]["source"],
            "policy.md"
        )

        self.assertIn(
            "missing",
            result[0]["excerpt"]
        )

    def test_api_workflow(self):

        chosen = []

        for name in [
            "sales.csv",
            "policy.md"
        ]:

            response = self.client.post(
                "/api/files",
                files={
                    "file": (
                        name,
                        (EXAMPLES / name).read_bytes(),
                        "text/plain"
                    )
                }
            )

            self.assertEqual(
                response.status_code,
                201
            )

            chosen.append(
                response.json()["id"]
            )

        r = self.client.post(
            "/api/jobs",
            json={
                "question": "Analyse missing amount and duplicate rows",
                "file_ids": chosen
            }
        )

        self.assertEqual(
            r.status_code,
            202
        )

        job = self.client.get(
            "/api/jobs/" + r.json()["id"]
        ).json()

        self.assertEqual(
            job["status"],
            "completed",
            job.get("error")
        )

        self.assertEqual(
            job["engine"],
            ENGINE
        )

        completed_agents = [

            event["agent"]

            for event in job["events"]

            if event["status"] == "done"
        ]

        expected_agents = [
            "Supervisor",
            "Research",
            "Data analyst",
            "Reviewer",
            "Report"
        ]

        self.assertEqual(
            completed_agents,
            expected_agents
        )

        skipped_agents = [

            event["agent"]

            for event in job["events"]

            if event["status"] == "skipped"
        ]

        self.assertIn(
            "Coding",
            skipped_agents
        )

        self.assertNotIn(
            "Coding",
            completed_agents
        )

        self.assertEqual(
            job["result"]["profiles"][0]["duplicate_rows"],
            1
        )

        self.assertGreater(
            len(job["result"]["evidence"]),
            0
        )

        self.assertIn(
            "Demo mode",
            job["result"]["report"]
        )

        self.assertEqual(
            len(self.client.get("/api/jobs").json()),
            1
        )

    def test_source_submission_preserves_code(self):

        source = "print(10 / 0)\n"

        expected_hash = hashlib.sha256(
            source.encode("utf-8")
        ).hexdigest()

        with patch(
            "agentos.main.execute_python"
        ) as executor:

            response = self.client.post(
                "/api/jobs/source-code",
                json={
                    "objective": "Handle division by zero",
                    "code": source,
                    "allow_repair": False
                }
            )

            self.assertEqual(
                response.status_code,
                201,
                response.text
            )

            job = response.json()

            self.assertEqual(
                job["status"],
                "completed"
            )

            self.assertEqual(
                job["mode"],
                "Demo"
            )

            result = job["result"]

            metadata = result["source_submission"]

            self.assertFalse(
                metadata["llm_generation_used"]
            )

            self.assertIsNone(
                result["execution"]
            )

            self.assertEqual(
                result["review_verdict"],
                "unverified"
            )

            self.assertEqual(
                metadata["code_hash"],
                expected_hash
            )

            preview = self.client.get(
                f"/api/jobs/{job['id']}/execution-preview"
            )

            self.assertEqual(
                preview.status_code,
                200
            )

            self.assertEqual(
                preview.json()["code"],
                source
            )

            self.assertEqual(
                preview.json()["code_hash"],
                expected_hash
            )

            denied = self.client.post(
                f"/api/jobs/{job['id']}/execute",
                json={
                    "approved": False,
                    "code_hash": expected_hash
                }
            )

            self.assertEqual(
                denied.status_code,
                400
            )

            executor.assert_not_called()

    def test_empty_task(self):

        r = self.client.post(
            "/api/jobs",
            json={
                "question": "   "
            }
        )

        self.assertEqual(
            r.status_code,
            400
        )

    def test_unknown_file(self):

        r = self.client.post(
            "/api/jobs",
            json={
                "question": "Test task",
                "file_ids": ["missing"]
            }
        )

        self.assertEqual(
            r.status_code,
            404
        )

    def test_upload_validation(self):

        r = self.client.post(
            "/api/files",
            files={
                "file": (
                    "bad.exe",
                    b"test",
                    "application/octet-stream"
                )
            }
        )

        self.assertEqual(
            r.status_code,
            400
        )

        r = self.client.post(
            "/api/files",
            files={
                "file": (
                    "bad.txt",
                    b"\xff",
                    "text/plain"
                )
            }
        )

        self.assertEqual(
            r.status_code,
            400
        )

    def test_llm_requires_configuration(self):

        r = self.client.post(
            "/api/jobs",
            json={
                "question": "Test model",
                "use_llm": True
            }
        )

        self.assertEqual(
            r.status_code,
            400
        )

    def test_ui(self):

        response = self.client.get("/")

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertIn(
            "AgentOS",
            response.text
        )


if __name__ == "__main__":

    unittest.main()