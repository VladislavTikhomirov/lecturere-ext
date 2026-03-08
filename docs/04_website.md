# Website (`website/`)

## 1. Overview

The `website` directory contains the companion web application for the Lecturer extension. It serves two primary purposes:
1.  **User Onboarding**: Provides a landing page, registration, and password management for users.
2.  **Authentication API**: Acts as the central authentication authority for the entire system.

## 2. Technology Stack

-   **Backend**: Node.js with the Express.js framework.
-   **Database**: SQLite for simple, file-based user storage.
-   **Frontend**: Plain HTML, CSS, and JavaScript.
-   **Password Hashing**: `bcrypt` for securely hashing user passwords.
-   **Email**: `nodemailer` for sending verification and password reset emails.
-   **Animations**: GSAP (GreenSock Animation Platform) for scroll-triggered animations on the landing page.

## 3. Project Structure

-   `server.js`: The main Express.js application file containing all API routes and server logic.
-   `database.js`: Initializes the SQLite database and creates the `users` table.
-   `db.sqlite`: The actual SQLite database file.
-   `package.json`: Defines project dependencies and scripts.
-   `.env`: Configuration file for environment variables (e.g., email credentials).
-   `public/`: Directory containing all static frontend assets.
    -   `index.html`: The main landing page.
    -   `register.html`: The user registration page.
    -   `forgot-password.html`: The page for initiating a password reset.
    -   `style.css`: The global stylesheet.
    -   `script.js`: Frontend JavaScript for handling form submissions and animations.

## 4. API Endpoints (`server.js`)

All API endpoints are defined in `server.js`.

### `POST /register`

-   **Purpose**: Registers a new user.
-   **Request Body**: `{ "firstname": "...", "lastname": "...", "email": "...", "password": "...", "marketing": (true|false) }`
-   **Workflow**:
    1.  Hashes the provided password using `bcrypt`.
    2.  Generates a random verification code.
    3.  Inserts the new user record into the `users` table with `is_verified` set to `0`.
    4.  Uses `nodemailer` to send the verification code to the user's email.
    5.  Returns a success message or an error if the email is already in use.

### `POST /verify`

-   **Purpose**: Verifies a new user's email address.
-   **Request Body**: `{ "email": "...", "otp": "..." }`
-   **Workflow**:
    1.  Checks if the provided email and OTP match a user record.
    2.  If they match, sets `is_verified` to `1` and nullifies the `verification_code`.
    3.  Returns a success or error message.

### `POST /login`

-   **Purpose**: Authenticates a user for the extension.
-   **Request Body**: `{ "email": "...", "password": "..." }`
-   **Workflow**:
    1.  Finds the user by email.
    2.  Checks that the user's account `is_verified`.
    3.  Compares the provided password with the stored hash using `bcrypt.compare()`.
    4.  Returns a success message if authentication passes, otherwise returns an error.

### `POST /forgot-password`

-   **Purpose**: Initiates the password reset process.
-   **Request Body**: `{ "email": "..." }`
-   **Workflow**:
    1.  Finds the user by email.
    2.  Generates a new random verification code and updates the user's record.
    3.  Sends the new code to the user's email.
    4.  Returns a success message or an error if the email is not found.

### `POST /reset-password`

-   **Purpose**: Completes the password reset process.
-   **Request Body**: `{ "email": "...", "otp": "...", "new-password": "..." }`
-   **Workflow**:
    1.  Verifies that the email and OTP are correct.
    2.  Hashes the new password.
    3.  Updates the user's password in the database and nullifies the verification code.
    4.  Returns a success or error message.

### `GET /users` (Debug)

-   **Purpose**: A simple debug endpoint to view all user records in the database.
-   **Response**: A JSON object containing all rows from the `users` table.
