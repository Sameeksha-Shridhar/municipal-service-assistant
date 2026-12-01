import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app


class ChatEndpointTests(unittest.TestCase):
    def setUp(self):
        app.app.config["TESTING"] = True
        self.client = app.app.test_client()

    def test_rejects_empty_message(self):
        response = self.client.post("/api/chat", json={"message": "  "})

        self.assertEqual(response.status_code, 400)
        self.assertIn("non-empty message", response.get_json()["error"])

    def test_rejects_non_string_location(self):
        response = self.client.post(
            "/api/chat",
            json={"message": "Water issue", "location": ["Ujire"]},
        )

        self.assertEqual(response.status_code, 400)

    def test_rejects_invalid_conversation_history(self):
        response = self.client.post(
            "/api/chat",
            json={
                "message": "Water issue",
                "messages": [{"role": ["user"], "content": "Previous question"}],
            },
        )

        self.assertEqual(response.status_code, 400)

    def test_reports_missing_api_key(self):
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "GEMINI_MODEL": "test-model"},
        ):
            response = self.client.post(
                "/api/chat",
                json={"message": "Water issue", "location": "Ujire"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn("not configured", response.get_json()["error"])

    def test_health_endpoint_remains_available(self):
        response = self.client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "success")

    def test_sends_location_and_history_to_gemini(self):
        completion = SimpleNamespace(text="Please share the affected area.")
        history = [{"role": "user", "content": "My street has no water."}]

        with (
            patch.dict(
                os.environ,
                {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "test-model"},
            ),
            patch("app.genai.Client") as gemini_client,
        ):
            gemini_client.return_value.models.generate_content.return_value = completion
            response = self.client.post(
                "/api/chat",
                json={
                    "message": "What should I include?",
                    "location": "Belthangady",
                    "messages": history,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"response": "Please share the affected area."},
        )
        gemini_client.assert_called_once_with(api_key="test-key")
        call = gemini_client.return_value.models.generate_content.call_args.kwargs
        self.assertEqual(call["model"], "test-model")
        self.assertIn("Belthangady", call["config"].system_instruction)
        self.assertEqual(call["contents"][0].role, "user")
        self.assertEqual(call["contents"][0].parts[0].text, history[0]["content"])
        self.assertEqual(call["contents"][-1].parts[0].text, "What should I include?")

    def test_retries_gemini_429_and_503_errors(self):
        for status_code in (429, 503):
            with self.subTest(status_code=status_code):
                with (
                    patch.dict(
                        os.environ,
                        {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "test-model"},
                    ),
                    patch("app.genai.Client") as gemini_client,
                    patch("app.time.sleep") as sleep,
                ):
                    generate = (
                        gemini_client.return_value.models.generate_content
                    )
                    generate.side_effect = [
                        app.errors.APIError(status_code, {"message": "temporary"}),
                        SimpleNamespace(text="Try again shortly."),
                    ]
                    response = self.client.post(
                        "/api/chat",
                        json={"message": "Water issue", "location": "Ujire"},
                    )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.get_json(),
                    {"response": "Try again shortly."},
                )
                self.assertEqual(generate.call_count, 2)
                sleep.assert_called_once_with(0.5)

    def test_returns_friendly_json_after_two_retries(self):
        with (
            patch.dict(
                os.environ,
                {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "test-model"},
            ),
            patch("app.genai.Client") as gemini_client,
            patch("app.time.sleep") as sleep,
        ):
            gemini_client.return_value.models.generate_content.side_effect = (
                app.errors.APIError(503, {"message": "secret traceback and key"})
            )
            response = self.client.post(
                "/api/chat",
                json={"message": "Water issue", "location": "Ujire"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.get_json(),
            {"error": "The AI service is temporarily unavailable. Please try again."},
        )
        self.assertNotIn("secret", response.get_data(as_text=True))
        self.assertEqual(
            gemini_client.return_value.models.generate_content.call_count,
            3,
        )
        self.assertEqual(sleep.call_count, 2)

    def test_returns_json_for_unexpected_gemini_error(self):
        with (
            patch.dict(
                os.environ,
                {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "test-model"},
            ),
            patch("app.genai.Client", side_effect=RuntimeError("secret details")),
        ):
            response = self.client.post(
                "/api/chat",
                json={"message": "Water issue", "location": "Ujire"},
            )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.get_json(),
            {"error": "The AI service is temporarily unavailable. Please try again."},
        )
        self.assertNotIn("secret details", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
