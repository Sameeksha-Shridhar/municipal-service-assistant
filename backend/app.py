import json
import os
import random
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from groq import APIConnectionError, APIStatusError, Groq

# Resolve .env relative to this file so startup location does not affect config.
load_dotenv(Path(__file__).with_name(".env"))

FRONTEND_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
app = Flask(
    __name__,
    static_folder=str(FRONTEND_DIST_DIR),
    static_url_path="",
)

frontend_url = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
allowed_origins = ["http://localhost:5173"]
if frontend_url:
    allowed_origins.append(frontend_url)
CORS(app, resources={r"/api/*": {"origins": allowed_origins}})

ALLOWED_LOCATIONS = {"Ujire", "Belthangady"}
MAX_HISTORY_MESSAGES = 20
KNOWLEDGE_BASE_DIR = Path(__file__).with_name("knowledge_base")
GROQ_MODEL = "openai/gpt-oss-120b"
COMPLAINT_CATEGORIES = (
    "Water supply",
    "Sanitation",
    "Garbage collection",
    "Drainage",
    "Roads",
    "Streetlights",
    "Property tax",
    "Other",
)
DEFAULT_DATABASE_PATH = Path(__file__).with_name("complaints.db")


def _resolve_database_path(database_path):
    path = Path(database_path).expanduser()
    if not path.is_absolute():
        path = Path(__file__).parent / path
    return path.resolve()


app.config["DATABASE_PATH"] = str(
    _resolve_database_path(
        os.getenv("DATABASE_PATH") or str(DEFAULT_DATABASE_PATH)
    )
)


def _connect_to_database():
    database_path = _resolve_database_path(app.config["DATABASE_PATH"])
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    connection = None
    try:
        connection = _connect_to_database()
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS complaints (
                complaint_id TEXT PRIMARY KEY,
                location TEXT NOT NULL CHECK (location IN ('Ujire', 'Belthangady')),
                service_category TEXT NOT NULL,
                exact_location TEXT NOT NULL,
                problem_description TEXT NOT NULL,
                contact_details TEXT,
                status TEXT NOT NULL DEFAULT 'Received',
                created_at TEXT NOT NULL
            )
            """
        )
        connection.commit()
    except (OSError, sqlite3.Error):
        if connection is not None:
            connection.rollback()
        app.logger.exception("Could not initialize the complaints database")
        raise
    finally:
        if connection is not None:
            connection.close()


def _public_complaint(row):
    return {
        "complaint_id": row["complaint_id"],
        "location": row["location"],
        "service_category": row["service_category"],
        "exact_location": row["exact_location"],
        "problem_description": row["problem_description"],
        "status": row["status"],
        "created_at": row["created_at"],
    }


initialize_database()


@app.get("/")
def frontend_index():
    return app.send_static_file("index.html")


@app.errorhandler(404)
def frontend_route_fallback(error):
    if (
        request.method not in {"GET", "HEAD"}
        or request.path == "/api"
        or request.path.startswith("/api/")
        or Path(request.path).suffix
    ):
        return error
    return app.send_static_file("index.html")


def load_knowledge_base(location):
    filename = "ujire.json" if location == "Ujire" else "belthangady.json"

    file_path = KNOWLEDGE_BASE_DIR / filename

    try:
        with open(file_path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        app.logger.exception("Could not load knowledge base for %s", location)
        return None

SYSTEM_INSTRUCTION = """You are CivicAssist AI, an AI municipal-service assistant for Ujire
and Belthangady, Karnataka.

Help residents with questions about water supply, sanitation, garbage collection,
property tax, drainage, roads, and streetlights. Use conversation history to
understand follow-up questions, but do not treat it as verification of local
rules or procedures.

Use only explicit, relevant, non-empty entries in the supplied Municipal
Knowledge Base to support local facts and procedures. Describe a local
procedure as official only when that procedure is explicitly supported by a
populated knowledge-base entry. A populated authority name alone does not
verify its departments, contact details, complaint channel, or procedures.

Never present general Indian municipal practices as confirmed procedures for
Ujire or Belthangady. Do not invent or assume complaint registers, complaint
boxes, ward-member procedures, departments, escalation offices, response
timelines, forms, portals, WhatsApp groups, submission channels, fees, office
timings, official links, or contact details. Do not claim to submit complaints
or access government databases.

When local information is missing or unverified, clearly say so. Do not direct
the resident to an assumed office or submission channel. Offer this concise
complaint-description template for use after they confirm the correct
submission channel:
Service/issue:
Exact location or landmark:
What happened and since when:
Impact:
Requested action:
Contact details (only if required by the confirmed channel):
Do not present this as an official form.

If offering a general, non-location-specific suggestion, clearly label it
exactly: "General guidance – not verified for this location." Never imply that
such guidance is a confirmed local procedure.

If the user's location is absent or unclear, ask whether they mean Ujire or
Belthangady before giving location-specific information. Keep answers concise,
simple, helpful, and transparent about uncertainty."""


@app.get("/api/health")
def health():
    """Confirm that the municipal assistant backend is available."""
    return jsonify(
        status="success",
        message="Municipal Service Assistant backend is running",
    )


@app.post("/api/complaints")
def register_complaint():
    """Save a demo complaint locally; it is not sent to a government service."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Request body must be a JSON object."), 400

    location = data.get("location")
    if not isinstance(location, str) or location.strip() not in ALLOWED_LOCATIONS:
        return jsonify(error="Location must be Ujire or Belthangady."), 400
    location = location.strip()

    service_category = data.get("service_category")
    if (
        not isinstance(service_category, str)
        or service_category.strip() not in COMPLAINT_CATEGORIES
    ):
        return jsonify(error="Choose a valid service category."), 400
    service_category = service_category.strip()

    exact_location = data.get("exact_location")
    if (
        not isinstance(exact_location, str)
        or not exact_location.strip()
        or len(exact_location.strip()) > 250
    ):
        return (
            jsonify(error="Enter an exact location or landmark (up to 250 characters)."),
            400,
        )
    exact_location = exact_location.strip()

    problem_description = data.get("problem_description")
    if (
        not isinstance(problem_description, str)
        or not problem_description.strip()
        or len(problem_description.strip()) > 4000
    ):
        return (
            jsonify(error="Enter a problem description (up to 4000 characters)."),
            400,
        )
    problem_description = problem_description.strip()

    contact_details = data.get("contact_details", "")
    if contact_details is None:
        contact_details = ""
    if not isinstance(contact_details, str) or len(contact_details.strip()) > 250:
        return (
            jsonify(error="Contact details must be text up to 250 characters."),
            400,
        )
    contact_details = contact_details.strip()

    now = datetime.now(timezone.utc)
    id_prefix = f"CIV-{now.year}-"
    created_at = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    connection = None
    try:
        connection = _connect_to_database()
        connection.execute("BEGIN IMMEDIATE")
        latest_sequence = connection.execute(
            """
            SELECT MAX(CAST(substr(complaint_id, 10) AS INTEGER))
            FROM complaints
            WHERE complaint_id LIKE ?
            """,
            (f"{id_prefix}%",),
        ).fetchone()[0]
        complaint_id = f"{id_prefix}{(latest_sequence or 0) + 1:04d}"
        connection.execute(
            """
            INSERT INTO complaints (
                complaint_id, location, service_category, exact_location,
                problem_description, contact_details, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                complaint_id,
                location,
                service_category,
                exact_location,
                problem_description,
                contact_details,
                "Received",
                created_at,
            ),
        )
        row = connection.execute(
            "SELECT * FROM complaints WHERE complaint_id = ?",
            (complaint_id,),
        ).fetchone()
        connection.commit()
    except (OSError, sqlite3.Error):
        if connection is not None:
            connection.rollback()
        app.logger.exception("Could not save demo complaint")
        return jsonify(error="Could not save the complaint. Please try again."), 500
    finally:
        if connection is not None:
            connection.close()

    return (
        jsonify(
            message=(
                "Demo complaint saved in this application; it was not submitted "
                "to a government service."
            ),
            complaint=_public_complaint(row),
        ),
        201,
    )


@app.get("/api/complaints/<complaint_id>")
def get_complaint(complaint_id):
    """Return a locally stored demo complaint without exposing contact details."""
    normalized_id = complaint_id.strip().upper()
    connection = None
    try:
        connection = _connect_to_database()
        row = connection.execute(
            "SELECT * FROM complaints WHERE complaint_id = ?",
            (normalized_id,),
        ).fetchone()
    except (OSError, sqlite3.Error):
        app.logger.exception("Could not retrieve demo complaint")
        return jsonify(error="Could not retrieve the complaint. Please try again."), 500
    finally:
        if connection is not None:
            connection.close()

    if row is None:
        return jsonify(error="Complaint ID was not found."), 404
    return jsonify(complaint=_public_complaint(row))


@app.post("/api/chat")
def chat():
    """Answer a municipal-service question using the backend-only Groq key."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Request body must be a JSON object."), 400

    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return jsonify(error="A non-empty message is required."), 400

    location = data.get("location")
    if location is not None and not isinstance(location, str):
        return jsonify(error="Location must be Ujire or Belthangady."), 400
    location = location.strip() if location else ""
    if location and location not in ALLOWED_LOCATIONS:
        return jsonify(error="Location must be Ujire or Belthangady."), 400

    history = data.get("messages", [])
    if not isinstance(history, list):
        return jsonify(error="Messages must be a list."), 400

    normalized_history = []
    for item in history[-MAX_HISTORY_MESSAGES:]:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("role"), str)
            or item["role"] not in {"user", "assistant"}
            or not isinstance(item.get("content"), str)
            or not item["content"].strip()
        ):
            return (
                jsonify(
                    error="Each previous message must have a valid role and non-empty content."
                ),
                400,
            )
        normalized_history.append(
            {
                "role": item["role"],
                "content": item["content"].strip(),
            }
        )

    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "your_groq_api_key_here":
        return (
            jsonify(
                error="The AI service is not configured. Add GROQ_API_KEY to backend/.env."
            ),
            503,
        )

    location_context = location or "not provided"

    knowledge_base = load_knowledge_base(location) if location else None

    knowledge_context = (
        json.dumps(knowledge_base, ensure_ascii=False, indent=2)
        if knowledge_base
        else "No municipal knowledge-base information is available."
    )

    system_instruction = (
        f"{SYSTEM_INSTRUCTION}\n\n"
        f"Selected location for this conversation: {location_context}.\n\n"
        f"Municipal Knowledge Base:\n{knowledge_context}\n\n"
        "Use only explicit, populated knowledge-base entries as evidence for "
        "local information. Missing fields and empty lists are unavailable; "
        "do not infer procedures, contacts, or submission channels from other fields."
    )
    messages = [
        {"role": "system", "content": system_instruction},
        *normalized_history,
        {"role": "user", "content": message.strip()},
    ]

    client = Groq(api_key=api_key, timeout=30.0, max_retries=0)
    for attempt in range(3):
        try:
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=messages,
            )
            answer = (
                response.choices[0].message.content if response.choices else None
            )
            break
        except APIStatusError as exc:
            if exc.status_code in {429, 500, 502, 503, 504}:
                if attempt < 2:
                    time.sleep((2 ** attempt) + random.uniform(0, 1))
                    continue
                if exc.status_code == 429:
                    app.logger.warning("Groq rate limit persisted after retries")
                    return (
                        jsonify(
                            error="The AI service is rate limited. Please try again shortly."
                        ),
                        429,
                    )
                app.logger.warning("Groq remained unavailable after retries")
                return (
                    jsonify(
                        error="The AI service is temporarily unavailable. Please try again."
                    ),
                    503,
                )

            app.logger.warning("Groq chat request failed (HTTP %s)", exc.status_code)
            return (
                jsonify(
                    error="The AI service is temporarily unavailable. Please try again."
                ),
                502,
            )
        except APIConnectionError:
            if attempt < 2:
                time.sleep((2 ** attempt) + random.uniform(0, 1))
                continue
            app.logger.warning("Groq connection failed after retries")
            return (
                jsonify(
                    error="The AI service is temporarily unavailable. Please try again."
                ),
                503,
            )
        except Exception:
            app.logger.exception("Groq chat request failed")
            return (
                jsonify(
                    error="The AI service is temporarily unavailable. Please try again."
                ),
                502,
            )

    if not isinstance(answer, str) or not answer.strip():
        app.logger.error("Groq returned an empty chat response")
        return (
            jsonify(
                error="The AI service returned an empty response. Please try again."
            ),
            502,
        )

    return jsonify(response=answer.strip())


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
