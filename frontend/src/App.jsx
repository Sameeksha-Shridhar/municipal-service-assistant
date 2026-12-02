
import { useState } from "react";
import "./App.css";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

const services = [
  { icon: "💧", name: "Water Services", question: "How can I report a water supply problem?" },
  { icon: "🗑️", name: "Sanitation", question: "How can I report missed garbage collection?" },
  { icon: "🏠", name: "Property Services", question: "How can I get information about property tax?" },
  { icon: "🏙️", name: "Civic Complaints", question: "How can I report a damaged road?" },
];

const complaintCategories = [
  "Water supply",
  "Sanitation",
  "Garbage collection",
  "Drainage",
  "Roads",
  "Streetlights",
  "Property tax",
  "Other",
];

async function requestComplaintData(url, options, fallbackMessage) {
  const response = await fetch(url, options);
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error("The server returned an invalid response. Please try again.");
  }

  if (!response.ok) {
    throw new Error(
      typeof data?.error === "string" ? data.error : fallbackMessage,
    );
  }
  return data;
}

function App() {
  const [location, setLocation] = useState("Ujire");
  const [message, setMessage] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [complaintMode, setComplaintMode] = useState("register");
  const [complaintForm, setComplaintForm] = useState({
    service_category: "",
    exact_location: "",
    problem_description: "",
    contact_details: "",
  });
  const [isSubmittingComplaint, setIsSubmittingComplaint] = useState(false);
  const [complaintError, setComplaintError] = useState("");
  const [createdComplaint, setCreatedComplaint] = useState(null);
  const [complaintId, setComplaintId] = useState("");
  const [isTrackingComplaint, setIsTrackingComplaint] = useState(false);
  const [trackingError, setTrackingError] = useState("");
  const [trackedComplaint, setTrackedComplaint] = useState(null);
  const [messages, setMessages] = useState([
    {
      sender: "bot",
      text: "Hello! Welcome to the AI Municipal Service Assistant. 👋\n\nI can help you find information about water services, sanitation, property services and civic complaints.\n\nWhat would you like help with today?"
    }
  ]);

  async function sendMessage(text) {
    const question = text.trim();
    if (!question || isLoading) return;

    const conversation = messages
      .filter((item) => !item.transient)
      .map((item) => ({
        role: item.sender === "bot" ? "assistant" : "user",
        content: item.text,
      }));
    setMessages((previous) => [...previous, { sender: "user", text: question }]);
    setMessage("");
    setIsLoading(true);

    try {
      const response = await fetch(`${API_BASE_URL}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: question,
          location,
          messages: conversation,
        }),
      });
      let data;
      try {
        data = await response.json();
      } catch {
        throw new Error(
          "Unable to reach the assistant. Check that the backend is running and try again.",
        );
      }

      if (!data || typeof data !== "object") {
        throw new Error("The server returned an invalid response. Please try again.");
      }
      if (!response.ok) {
        throw new Error(
          typeof data.error === "string"
            ? data.error
            : "The assistant could not answer right now.",
        );
      }
      if (typeof data.response !== "string" || !data.response.trim()) {
        throw new Error("The assistant returned an invalid response. Please try again.");
      }

      setMessages((previous) => [
        ...previous,
        { sender: "bot", text: data.response },
      ]);
    } catch (error) {
      setMessages((previous) => [
        ...previous,
        {
          sender: "bot",
          text: error instanceof TypeError
            ? "Unable to reach the assistant. Check that the backend is running and try again."
            : error instanceof Error
              ? error.message
              : "Unable to reach the assistant. Check your connection and try again.",
          transient: true,
        },
      ]);
    } finally {
      setIsLoading(false);
    }
  }

  async function registerComplaint(event) {
    event.preventDefault();
    setIsSubmittingComplaint(true);
    setComplaintError("");
    setCreatedComplaint(null);

    try {
      const data = await requestComplaintData(
        `${API_BASE_URL}/api/complaints`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...complaintForm, location }),
        },
        "Unable to save the demo complaint. Please try again.",
      );
      if (!data.complaint) {
        throw new Error("The server returned an invalid complaint response.");
      }
      setCreatedComplaint(data.complaint);
      setComplaintForm({
        service_category: "",
        exact_location: "",
        problem_description: "",
        contact_details: "",
      });
    } catch (error) {
      setComplaintError(
        error instanceof TypeError
          ? "Unable to reach the server. Please try again."
          : error instanceof Error
            ? error.message
            : "Unable to save the demo complaint. Please try again.",
      );
    } finally {
      setIsSubmittingComplaint(false);
    }
  }

  async function trackComplaint(event) {
    event.preventDefault();
    const requestedId = complaintId.trim().toUpperCase();
    if (!requestedId) {
      setTrackingError("Enter a complaint ID to check its status.");
      setTrackedComplaint(null);
      return;
    }

    setIsTrackingComplaint(true);
    setTrackingError("");
    setTrackedComplaint(null);
    try {
      const data = await requestComplaintData(
        `${API_BASE_URL}/api/complaints/${encodeURIComponent(requestedId)}`,
        undefined,
        "Unable to retrieve this complaint. Please try again.",
      );
      if (!data.complaint) {
        throw new Error("The server returned an invalid complaint response.");
      }
      setTrackedComplaint(data.complaint);
    } catch (error) {
      setTrackingError(
        error instanceof TypeError
          ? "Unable to reach the server. Please try again."
          : error instanceof Error
            ? error.message
            : "Unable to retrieve this complaint. Please try again.",
      );
    } finally {
      setIsTrackingComplaint(false);
    }
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon">🏛️</div>
          <div>
            <h2>CivicAssist AI</h2>
            <p>Municipal Service Assistant</p>
          </div>
        </div>

        <div className="location">
          <span>📍</span>
          <select
            value={location}
            onChange={(e) => setLocation(e.target.value)}
          >
            <option value="Ujire">Ujire</option>
            <option value="Belthangady">Belthangady</option>
          </select>
        </div>
      </header>

      <main className="main-container">
        <section className="welcome-section">
          <span className="eyebrow">YOUR LOCAL CIVIC HELPER</span>
          <h1>How can we help you today?</h1>
          <p>
            Get guidance about local government and civic services
            in {location}, Karnataka.
          </p>
        </section>

        <section className="services-section">
          <h3>Explore Municipal Services</h3>

          <div className="service-grid">
            {services.map((service) => (
              <button
                className="service-card"
                key={service.name}
                onClick={() => sendMessage(service.question)}
                disabled={isLoading}
              >
                <span className="service-icon">{service.icon}</span>
                <span>{service.name}</span>
                <span className="card-arrow">↗</span>
              </button>
            ))}
          </div>
        </section>

        <section className="complaints-section" aria-labelledby="complaints-title">
          <div className="complaints-heading">
            <div>
              <h3 id="complaints-title">Complaints</h3>
              <p>Save a demo complaint here and check its current status.</p>
            </div>
          </div>
          <p className="demo-notice">
            Demo only: complaints are stored in this application and are not
            submitted to a government service.
          </p>

          <div className="complaint-tabs" aria-label="Complaint options">
            <button
              type="button"
              className={complaintMode === "register" ? "active" : ""}
              aria-pressed={complaintMode === "register"}
              onClick={() => setComplaintMode("register")}
            >
              Register Complaint
            </button>
            <button
              type="button"
              className={complaintMode === "track" ? "active" : ""}
              aria-pressed={complaintMode === "track"}
              onClick={() => setComplaintMode("track")}
            >
              Track Complaint
            </button>
          </div>

          {complaintMode === "register" ? (
            <form className="complaint-form" onSubmit={registerComplaint}>
              <label>
                Selected location
                <input value={location} readOnly />
              </label>
              <label>
                Service category
                <select
                  name="service_category"
                  value={complaintForm.service_category}
                  onChange={(event) =>
                    setComplaintForm((current) => ({
                      ...current,
                      service_category: event.target.value,
                    }))
                  }
                  required
                >
                  <option value="">Select a category</option>
                  {complaintCategories.map((category) => (
                    <option key={category} value={category}>
                      {category}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Exact location or landmark
                <input
                  name="exact_location"
                  value={complaintForm.exact_location}
                  onChange={(event) =>
                    setComplaintForm((current) => ({
                      ...current,
                      exact_location: event.target.value,
                    }))
                  }
                  maxLength={250}
                  required
                />
              </label>
              <label>
                Problem description
                <textarea
                  name="problem_description"
                  value={complaintForm.problem_description}
                  onChange={(event) =>
                    setComplaintForm((current) => ({
                      ...current,
                      problem_description: event.target.value,
                    }))
                  }
                  rows={4}
                  maxLength={4000}
                  required
                />
              </label>
              <label>
                Contact details <span className="optional-label">(optional)</span>
                <input
                  name="contact_details"
                  value={complaintForm.contact_details}
                  onChange={(event) =>
                    setComplaintForm((current) => ({
                      ...current,
                      contact_details: event.target.value,
                    }))
                  }
                  maxLength={250}
                />
              </label>
              {complaintError && (
                <p className="complaint-error" role="alert">
                  {complaintError}
                </p>
              )}
              <button
                className="complaint-submit"
                type="submit"
                disabled={isSubmittingComplaint}
              >
                {isSubmittingComplaint ? "Saving..." : "Save Demo Complaint"}
              </button>
              {createdComplaint && (
                <div className="complaint-success" role="status">
                  <h4>Demo complaint saved</h4>
                  <p>
                    This record is stored in this application only and was not
                    submitted to a government service.
                  </p>
                  <span>Complaint ID</span>
                  <strong>{createdComplaint.complaint_id}</strong>
                  <span>Status: {createdComplaint.status}</span>
                  <p>Keep this ID to check the status later.</p>
                </div>
              )}
            </form>
          ) : (
            <div className="complaint-tracker">
              <form className="track-form" onSubmit={trackComplaint}>
                <label htmlFor="complaint-id">Complaint ID</label>
                <div className="track-controls">
                  <input
                    id="complaint-id"
                    value={complaintId}
                    onChange={(event) => {
                      setComplaintId(event.target.value.toUpperCase());
                      setTrackedComplaint(null);
                      setTrackingError("");
                    }}
                    placeholder="CIV-2026-0001"
                    maxLength={32}
                    required
                  />
                  <button type="submit" disabled={isTrackingComplaint}>
                    {isTrackingComplaint ? "Checking..." : "Check status"}
                  </button>
                </div>
              </form>
              {trackingError && (
                <p className="complaint-error" role="alert">
                  {trackingError}
                </p>
              )}
              {trackedComplaint && (
                <div className="tracked-complaint" aria-live="polite">
                  <div className="tracked-heading">
                    <h4>{trackedComplaint.complaint_id}</h4>
                    <span className="status-badge">{trackedComplaint.status}</span>
                  </div>
                  <dl>
                    <div>
                      <dt>Location</dt>
                      <dd>{trackedComplaint.location}</dd>
                    </div>
                    <div>
                      <dt>Service</dt>
                      <dd>{trackedComplaint.service_category}</dd>
                    </div>
                    <div>
                      <dt>Exact location</dt>
                      <dd>{trackedComplaint.exact_location}</dd>
                    </div>
                    <div>
                      <dt>Description</dt>
                      <dd>{trackedComplaint.problem_description}</dd>
                    </div>
                    <div>
                      <dt>Created</dt>
                      <dd>{new Date(trackedComplaint.created_at).toLocaleString()}</dd>
                    </div>
                  </dl>
                  <p className="demo-notice">
                    This is an application demo status, not a government case status.
                  </p>
                </div>
              )}
            </div>
          )}
        </section>

        <section className="chat-section">
          <div className="chat-heading">
            <div>
              <h3>Chat with CivicAssist</h3>
              <p>Ask your questions in simple English</p>
            </div>
            <span className="online-status">● Online</span>
          </div>

          <div className="chat-messages">
            {messages.map((item, index) => (
              <div
                key={index}
                className={`message-row ${item.sender}`}
              >
                {item.sender === "bot" && (
                  <div className="bot-avatar">🏛️</div>
                )}
                <div className="message-bubble">
                  {item.text}
                </div>
              </div>
            ))}
            {isLoading && (
              <div className="message-row bot" role="status" aria-live="polite">
                <div className="bot-avatar">🏛️</div>
                <div className="message-bubble loading-message">Thinking...</div>
              </div>
            )}
          </div>

          <form
            className="chat-input"
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(message);
            }}
          >
            <input
              type="text"
              placeholder="Type your municipal service question..."
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              aria-label="Municipal service question"
            />
            <button type="submit" disabled={!message.trim() || isLoading}>
              {isLoading ? "Sending..." : "Send ➤"}
            </button>
          </form>

          <p className="disclaimer">
            AI-generated guidance will be based on available verified
            information. Always confirm official procedures with
            the relevant local authority.
          </p>
        </section>
      </main>

      <footer>
        AI Municipal Service Assistant · Ujire / Belthangady
      </footer>
    </div>
  );
}

export default App;
