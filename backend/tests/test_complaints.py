import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app


class ComplaintEndpointTests(unittest.TestCase):
    def setUp(self):
        self.original_database_path = app.app.config["DATABASE_PATH"]
        self.temp_dir = tempfile.TemporaryDirectory()
        app.app.config["DATABASE_PATH"] = os.path.join(
            self.temp_dir.name, "test-complaints.sqlite3"
        )
        app.initialize_database()
        app.app.config["TESTING"] = True
        self.client = app.app.test_client()
        self.complaint_data = {
            "location": "Ujire",
            "service_category": "Roads",
            "exact_location": "Near the bus stop",
            "problem_description": "A pothole is making the road difficult to use.",
            "contact_details": "resident@example.com",
        }

    def tearDown(self):
        app.app.config["DATABASE_PATH"] = self.original_database_path
        self.temp_dir.cleanup()

    def test_creates_sequential_demo_complaints_and_tracks_status(self):
        first = self.client.post("/api/complaints", json=self.complaint_data)
        second = self.client.post("/api/complaints", json=self.complaint_data)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        expected_prefix = f"CIV-{datetime.now(timezone.utc).year}-"
        self.assertEqual(
            first.get_json()["complaint"]["complaint_id"],
            f"{expected_prefix}0001",
        )
        self.assertEqual(
            second.get_json()["complaint"]["complaint_id"],
            f"{expected_prefix}0002",
        )
        self.assertIn("not submitted", first.get_json()["message"])
        self.assertEqual(first.get_json()["complaint"]["status"], "Received")

        complaint_id = first.get_json()["complaint"]["complaint_id"]
        tracked = self.client.get(f"/api/complaints/{complaint_id}")

        self.assertEqual(tracked.status_code, 200)
        self.assertEqual(tracked.get_json()["complaint"]["status"], "Received")
        self.assertEqual(
            tracked.get_json()["complaint"]["problem_description"],
            self.complaint_data["problem_description"],
        )
        self.assertNotIn("contact_details", tracked.get_json()["complaint"])

        connection = sqlite3.connect(app.app.config["DATABASE_PATH"])
        try:
            stored_contact = connection.execute(
                "SELECT contact_details FROM complaints WHERE complaint_id = ?",
                (complaint_id,),
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(stored_contact, self.complaint_data["contact_details"])

    def test_relative_database_path_is_consistent_across_working_directories(self):
        backend_dir = Path(app.__file__).parent
        original_directory = os.getcwd()
        with (
            tempfile.TemporaryDirectory(dir=backend_dir) as database_directory,
            tempfile.TemporaryDirectory() as first_working_directory,
            tempfile.TemporaryDirectory() as second_working_directory,
        ):
            relative_database_path = Path(database_directory).relative_to(
                backend_dir
            ) / "complaints.sqlite3"
            app.app.config["DATABASE_PATH"] = str(relative_database_path)
            try:
                os.chdir(first_working_directory)
                app.initialize_database()
                created = self.client.post(
                    "/api/complaints",
                    json=self.complaint_data,
                )
                self.assertEqual(created.status_code, 201)
                complaint_id = created.get_json()["complaint"]["complaint_id"]

                os.chdir(second_working_directory)
                app.initialize_database()
                tracked = self.client.get(f"/api/complaints/{complaint_id}")
                self.assertEqual(tracked.status_code, 200)
                self.assertEqual(
                    tracked.get_json()["complaint"]["complaint_id"],
                    complaint_id,
                )
            finally:
                os.chdir(original_directory)

    def test_rejects_invalid_complaint_fields(self):
        invalid_payloads = (
            {**self.complaint_data, "location": "Mangaluru"},
            {**self.complaint_data, "service_category": "Unknown service"},
            {**self.complaint_data, "exact_location": "  "},
            {**self.complaint_data, "problem_description": ""},
            {**self.complaint_data, "contact_details": ["not", "text"]},
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post("/api/complaints", json=payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.get_json())

        invalid_json = self.client.post(
            "/api/complaints",
            data="not json",
            content_type="application/json",
        )
        self.assertEqual(invalid_json.status_code, 400)

    def test_unknown_complaint_id_returns_not_found(self):
        response = self.client.get("/api/complaints/CIV-2026-9999")

        self.assertEqual(response.status_code, 404)
        self.assertIn("not found", response.get_json()["error"])

    def test_existing_groq_chat_still_works(self):
        completion = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Please share the affected area.")
                )
            ]
        )
        groq_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=completion))
            )
        )
        history = [{"role": "user", "content": "There is a pothole nearby."}]

        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}),
            patch.object(app, "Groq", return_value=groq_client),
        ):
            response = self.client.post(
                "/api/chat",
                json={
                    "message": "What details should I note?",
                    "location": "Ujire",
                    "messages": history,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"response": "Please share the affected area."},
        )
        request_messages = groq_client.chat.completions.create.call_args.kwargs[
            "messages"
        ]
        self.assertEqual(request_messages[1], history[0])


if __name__ == "__main__":
    unittest.main()
