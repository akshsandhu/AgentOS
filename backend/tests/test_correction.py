import json
import tempfile
import unittest

from agentos.store import Store
from agentos.workflow import execute, ENGINE


class MockLLM:

    def __init__(self):
        self.review_count = 0

    def complete(self, system, prompt):

        system = system.lower()

        if "routing supervisor" in system:

            return json.dumps({
                "classification": "coding",
                "agents": ["Coding"],
                "reason": "The task requires programming.",
                "steps": ["Generate", "Review", "Correct"]
            })

        if "critical verification agent" in system:

            self.review_count += 1

            if self.review_count == 1:

                return json.dumps({
                    "verdict": "revise",
                    "target": "Coding",
                    "issues": ["Missing boundary validation."],
                    "feedback": "Handle insufficient distinct values."
                })

            return json.dumps({
                "verdict": "pass",
                "target": None,
                "issues": [],
                "feedback": "Correction accepted."
            })

        if "coding correction agent" in system:

            return (
                "def third_highest(values):\n"
                "    unique = sorted(set(values), reverse=True)\n"
                "    return unique[2] if len(unique) >= 3 else None"
            )

        if "coding agent" in system:

            return (
                "def third_highest(values):\n"
                "    return sorted(set(values), reverse=True)[2]"
            )

        if "report agent" in system:

            return "The proposed function was corrected and reviewed."

        raise AssertionError("Unexpected LLM request.")


class CorrectionTest(unittest.TestCase):

    def test_automatic_correction(self):

        with tempfile.TemporaryDirectory() as directory:

            store = Store(directory)

            llm = MockLLM()

            job = store.create_job(
                "Generate a function for third-highest salary.",
                [],
                "LLM",
                ENGINE
            )

            execute(store, job, llm)

            final_job = store.get_job(job["id"])

            self.assertEqual(
                final_job["status"],
                "completed",
                final_job.get("error")
            )

            self.assertEqual(
                final_job["result"]["revision_count"], 1
            )

            self.assertEqual(
                final_job["result"]["review_verdict"], "pass"
            )

            self.assertEqual(llm.review_count, 2)

            print("Automatic correction verified successfully.")


if __name__ == "__main__":
    unittest.main()