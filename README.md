# Lecturer Extension & Backend

This project contains a Chrome extension and a backend system composed of two main parts: a Python-based RAG (Retrieval-Augmented Generation) API and a Node.js-based website for user authentication.

## 1. Project Structure

-   `canvas-crawler/`: The Chrome extension source code.
-   `backend/`: The Python RAG API for document processing and querying.
-   `website/`: The Node.js companion website for user registration, login, and password management.
-   `docs/`: Detailed documentation for the different parts of the system.

## 2. Getting Started

### Prerequisites

-   **Node.js and npm**: Required for the authentication website.
-   **Python 3.8+ and pip**: Required for the RAG backend.
-   **A running Ollama instance**: The RAG backend relies on an Ollama server for interacting with local language models. Please ensure you have Ollama installed and running.

---

## 3. Running the Python RAG Backend

The backend server handles document ingestion and querying.

1.  **Navigate to the backend directory:**
    ```sh
    cd backend
    ```

2.  **Create a virtual environment:**
    ```sh
    python -m venv .venv
    source .venv/bin/activate  # On Windows, use `.venv\Scripts\activate`
    ```

3.  **Install Python dependencies:**
    ```sh
    pip install -r requirements.txt
    ```

4.  **(Optional) Set API Key for Web Fallback:**
    The optimized RAG pipeline can fall back to a web search if no local documents are found. This requires an API key from [Tavily AI](https://tavily.com/).
    -   Create a file named `.env` in the `backend` directory.
    -   Add your API key to it:
        ```
        TAVILY_API_KEY=your_tavily_api_key
        ```

5.  **Run the FastAPI server:**
    ```sh
    uvicorn main:app --reload
    ```
    The backend API will now be running at `http://127.0.0.1:8000`.

---

## 4. Running the Node.js Authentication Website

The website handles all user authentication and management.

1.  **Navigate to the website directory:**
    ```sh
    cd website
    ```

2.  **Install Node.js dependencies:**
    ```sh
    npm install
    ```

3.  **Configure Email Service:**
    -   The website uses `nodemailer` to send verification and password reset emails. You need to provide SMTP credentials.
    -   Open the `.env` file in the `website` directory.
    -   Fill in your SMTP server details and credentials:
        ```
        EMAIL_HOST=smtp.example.com
        EMAIL_PORT=587
        EMAIL_USER=your_email@example.com
        EMAIL_PASS=your_email_password_or_app_password
        ```
    -   **Note for Gmail users**: You must use an "App Password". See the Google Support page on how to [generate an App Password](https://support.google.com/accounts/answer/185833).

4.  **Run the Node.js server:**
    ```sh
    node server.js
    ```
    The website will now be running at `http://localhost:3000`.

---

## 5. Loading the Chrome Extension

1.  **Open Chrome** and navigate to `chrome://extensions`.
2.  **Enable "Developer mode"** using the toggle in the top-right corner.
3.  Click the **"Load unpacked"** button.
4.  Select the `canvas-crawler` directory from this project.

The Lecturer extension icon should now appear in your browser's toolbar. You can click it to open the login interface.


## 6. Clearing the data after a test run

1. **Go to terminal** rm -rf backend/lance_db/* backend/uploads/* website/uploads/* && sqlite3 website/db.sqlite "DELETE FROM chat_history; DELETE FROM photos; DELETE FROM documents; DELETE FROM conversations;"
2. **Clearing the node server** lsof -ti:3000 | xargs kill -9 2>/dev/null; sleep 1; echo "Port 3000 cleared"
