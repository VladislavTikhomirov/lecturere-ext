const express = require('express');
const path = require('path');
const db = require('./database.js');
const bcrypt = require('bcrypt');
const nodemailer = require('nodemailer');
const jwt = require('jsonwebtoken');
const multer = require('multer');
const fs = require('fs');
const crypto = require('crypto');
const fetch = (...args) => import('node-fetch').then(({default: f}) => f(...args));
const FormData = require('form-data');
const cookieParser = require('cookie-parser');
const cors = require('cors');
const rateLimit = require('express-rate-limit');
require('dotenv').config();

// Fail fast on missing required secrets
if (!process.env.JWT_SECRET) {
    throw new Error('JWT_SECRET environment variable is required');
}
if (!process.env.INTERNAL_API_TOKEN) {
    throw new Error('INTERNAL_API_TOKEN environment variable is required');
}

const app = express();
const port = 3000;
const BACKEND_URL = process.env.BACKEND_URL || 'http://127.0.0.1:8000';
const INTERNAL_API_TOKEN = process.env.INTERNAL_API_TOKEN;

function generateVerificationCode() {
    return crypto.randomBytes(3).toString('hex').toUpperCase();
}

function internalHeaders(extra = {}) {
    return { 'X-Internal-Token': INTERNAL_API_TOKEN, ...extra };
}

const authLimiter = rateLimit({
    windowMs: 15 * 60 * 1000,
    max: 10,
    standardHeaders: true,
    legacyHeaders: false,
    message: { error: 'Too many requests, please try again later.' },
});

// Create uploads directory if it doesn't exist
const uploadDir = 'uploads';
if (!fs.existsSync(uploadDir)){
    fs.mkdirSync(uploadDir);
}

const storage = multer.diskStorage({
    destination: function (req, file, cb) {
        cb(null, uploadDir)
    },
    filename: function (req, file, cb) {
        cb(null, Date.now() + '-' + file.originalname)
    }
});

const upload = multer({ storage: storage });

// Photo upload config — MIME filter + 10MB limit
const photoUpload = multer({
    storage: storage,
    limits: { fileSize: 10 * 1024 * 1024 },
    fileFilter: function (req, file, cb) {
        const allowed = ['image/jpeg', 'image/png', 'image/webp', 'image/gif'];
        if (allowed.includes(file.mimetype)) cb(null, true);
        else cb(new Error('Only image files (JPEG, PNG, WEBP, GIF) are allowed'), false);
    }
});

// Document upload config — MIME filter + 25MB limit
const ALLOWED_DOC_MIME = new Set([
    'application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document', // .docx
    'application/vnd.openxmlformats-officedocument.presentationml.presentation', // .pptx
    'application/msword', // legacy .doc (often used by clients)
    'application/vnd.ms-powerpoint', // legacy .ppt
    'text/plain',
]);
const ALLOWED_DOC_EXT = /\.(pdf|docx|pptx|txt)$/i;
const documentUpload = multer({
    storage: storage,
    limits: { fileSize: 25 * 1024 * 1024 },
    fileFilter: function (req, file, cb) {
        if (ALLOWED_DOC_MIME.has(file.mimetype) || ALLOWED_DOC_EXT.test(file.originalname)) {
            cb(null, true);
        } else {
            cb(new Error('Only PDF, DOCX, PPTX, or TXT documents are allowed'), false);
        }
    }
});

function handleUploadErrors(uploader) {
    return (req, res, next) => {
        uploader(req, res, (err) => {
            if (err) {
                return res.status(400).json({ error: err.message || 'Upload rejected' });
            }
            next();
        });
    };
}

// IMPORTANT: For production, you should replace 'http://localhost:3000'
// and 'null' (for the extension) with your specific frontend and extension origins.
const corsOptions = {
    origin: ['http://localhost:3000', 'null'], // 'null' is often the origin for file-based chrome extensions
    credentials: true, // This is important for cookies
};

app.use(cors(corsOptions));
app.use(express.static('public'));
app.use(express.json());
app.use(cookieParser());


// Create a nodemailer transporter
// Make sure to set the following in your .env file:
// EMAIL_HOST, EMAIL_PORT, EMAIL_USER, EMAIL_PASS
const transporter = nodemailer.createTransport({
    host: process.env.EMAIL_HOST,
    port: process.env.EMAIL_PORT,
    secure: process.env.EMAIL_PORT == 465, // true for 465, false for other ports
    auth: {
        user: process.env.EMAIL_USER,
        pass: process.env.EMAIL_PASS
    }
});

function getEmailTemplate(title, code) {
    const codeBoxes = code.split('').map(char => 
        `<span style="display: inline-block; width: 40px; height: 50px; line-height: 50px; text-align: center; background-color: #f0f0f0; border-radius: 5px; margin: 0 5px; font-size: 24px; font-weight: bold;">${char}</span>`
    ).join('');

    return `
        <div style="font-family: Arial, sans-serif; color: #333; max-width: 600px; margin: auto; border: 1px solid #eee; padding: 20px;">
            <h2 style="color: #000; text-align: center;">${title}</h2>
            <p>Your verification code is:</p>
            <div style="text-align: center; margin: 20px 0;">
                ${codeBoxes}
            </div>
            <hr>
            <div style="background-color: #f8d7da; color: #721c24; border: 1px solid #f5c6cb; padding: 15px; border-radius: 5px; margin-top: 20px;">
                <h4 style="margin-top: 0;">Security Warning</h4>
                <p style="margin-bottom: 0;">This code is for your exclusive use. If you did not request this code, or if someone asked you to provide it, please disregard this email and do not share the code. Your account security is important to us.</p>
            </div>
            <p style="font-size: 12px; color: #888; text-align: center; margin-top: 20px;">
                &copy; 2026 Lecturer. All rights reserved.
            </p>
        </div>
    `;
}

function getThankYouEmailTemplate() {
    return `
        <div style="font-family: Arial, sans-serif; color: #333; max-width: 600px; margin: auto; border: 1px solid #eee; padding: 20px;">
            <div style="text-align: center;">
                <img src="thankyou_wedge.png" alt="Thank You" style="max-width: 100%; height: auto;">
            </div>
            <h2 style="color: #000; text-align: center;">Welcome Aboard!</h2>
            <p>Thank you for verifying your account. We're thrilled to have you as part of the Lecturer community.</p>
            <p>From the entire team, we want to extend our warmest welcome. We're constantly working to build tools that make learning more effective and accessible, and your support means the world to us.</p>
            <div style="text-align: center; margin: 30px 0;">
                <a href="http://localhost:3000" style="background-color: #000; color: #fff; padding: 15px 30px; text-decoration: none; border-radius: 5px; font-weight: bold;">Explore Features</a>
            </div>
            <p style="font-size: 12px; color: #888; text-align: center; margin-top: 20px;">
                &copy; 2026 Lecturer. All rights reserved.
            </p>
        </div>
    `;
}


// Home route
app.get('/', (req, res) => {
  res.sendFile(path.join(__dirname, 'public', 'index.html'));
});

// Route for the login page
app.get('/login', (req, res) => {
    res.sendFile(path.join(__dirname, 'public', 'login.html'));
});

// Route for the registration page
app.get('/register', (req, res) => {
    res.sendFile(path.join(__dirname, 'public', 'register.html'));
});

// Route for the forgot password page
app.get('/forgot-password', (req, res) => {
    res.sendFile(path.join(__dirname, 'public', 'forgot-password.html'));
});

// Route for the explore features page
app.get('/explore-features', (req, res) => {
    res.sendFile(path.join(__dirname, 'public', 'explore-features.html'));
});

// Handle registration
app.post('/register', authLimiter, async (req, res) => {
    const { firstname, lastname, email, password, marketing } = req.body;
    const salt = await bcrypt.genSalt(10);
    const hashedPassword = await bcrypt.hash(password, salt);
    const verificationCode = generateVerificationCode();

    const sql = `INSERT INTO users (firstname, lastname, email, password, marketing, verification_code) VALUES (?,?,?,?,?,?)`;
    const params = [firstname, lastname, email, hashedPassword, marketing ? 1 : 0, verificationCode];
    
    db.run(sql, params, async function(err) {
        if (err) {
            if (err.message.includes("UNIQUE constraint failed")) {
                res.status(400).json({"error": "Email already in use"});
            } else {
                res.status(400).json({"error": err.message});
            }
            return;
        }
        
        try {
            await transporter.sendMail({
                from: `"Lecturer" <${process.env.EMAIL_USER}>`,
                to: email,
                subject: "Verify your email address",
                text: `Your verification code is: ${verificationCode}`,
                html: getEmailTemplate("Verify Your Email", verificationCode)
            });
            res.json({
                "message": "success",
                "data": { id: this.lastID }
            });
        } catch (emailError) {
            res.status(500).json({"error": "Failed to send verification email."});
        }
    });
});

// Handle verification
app.post('/verify', (req, res) => {
    const { email, otp } = req.body;
    const sql = `SELECT * FROM users WHERE email = ? AND verification_code = ?`;
    
    db.get(sql, [email, otp], (err, row) => {
        if (err || !row) {
            res.status(400).json({"error": "Invalid verification code"});
            return;
        }

        const updateSql = `UPDATE users SET is_verified = 1, verification_code = NULL WHERE id = ?`;
        db.run(updateSql, [row.id], function(err) {
            if (err) {
                res.status(400).json({"error": err.message});
                return;
            }

            // Send thank you email
            transporter.sendMail({
                from: `"Lecturer" <${process.env.EMAIL_USER}>`,
                to: email,
                subject: "Welcome to Lecturer!",
                html: getThankYouEmailTemplate()
            }).catch(emailError => {});
            
            const token = jwt.sign({ id: row.id, email: row.email }, process.env.JWT_SECRET, { expiresIn: '1h' });
            res.cookie('auth_token', token, {
                httpOnly: true,
                secure: process.env.NODE_ENV === 'production', // Use secure cookies in production
                sameSite: 'strict',
                maxAge: 3600000 // 1 hour
            });
            res.json({"message": "success"});
        });
    });
});

// Handle forgot password — always responds generically to prevent email enumeration
app.post('/forgot-password', authLimiter, async (req, res) => {
    const { email } = req.body;
    const verificationCode = generateVerificationCode();
    const sql = `UPDATE users SET verification_code = ? WHERE email = ?`;
    const genericResponse = { message: 'success' };

    db.run(sql, [verificationCode, email], async function(err) {
        // Whether the email exists or not, respond identically.
        if (!err && this.changes > 0) {
            try {
                await transporter.sendMail({
                    from: `"Lecturer" <${process.env.EMAIL_USER}>`,
                    to: email,
                    subject: "Password Reset Code",
                    text: `Your password reset code is: ${verificationCode}`,
                    html: getEmailTemplate("Password Reset", verificationCode)
                });
            } catch (emailError) {
                // Swallow — surfacing email failures would leak account existence.
            }
        }
        res.json(genericResponse);
    });
});

// Handle reset password
app.post('/reset-password', async (req, res) => {
    const { email, otp, 'new-password': newPassword } = req.body;
    const salt = await bcrypt.genSalt(10);
    const hashedPassword = await bcrypt.hash(newPassword, salt);
    const sql = `UPDATE users SET password = ?, verification_code = NULL WHERE email = ? AND verification_code = ?`;
    
    db.run(sql, [hashedPassword, email, otp], function(err) {
        if (err || this.changes === 0) {
            res.status(400).json({"error": "Invalid verification code or email"});
            return;
        }
        res.json({"message": "success"});
    });
});

// Handle login
app.post('/login', authLimiter, (req, res) => {
    const { email, password } = req.body;
    const sql = `SELECT * FROM users WHERE email = ?`;
    
    db.get(sql, [email], async (err, row) => {
        if (err || !row) {
            return res.status(400).json({"error": "Invalid email or password"});
        }

        if (!row.is_verified) {
            return res.status(401).json({"error": "Please verify your email before logging in."});
        }

        const match = await bcrypt.compare(password, row.password);
        if (match) {
            const token = jwt.sign({ id: row.id, email: row.email }, process.env.JWT_SECRET, { expiresIn: '1h' });
            res.cookie('auth_token', token, {
                httpOnly: true,
                secure: process.env.NODE_ENV === 'production',
                sameSite: 'strict',
                maxAge: 3600000 // 1 hour
            });
            res.json({"message": "success"});
        } else {
            res.status(400).json({"error": "Invalid email or password"});
        }
    });
});

// Handle logout
app.post('/logout', (req, res) => {
    res.clearCookie('auth_token');
    res.json({ message: 'Logged out successfully' });
});


// Middleware to verify token
function verifyToken(req, res, next) {
    const token = req.cookies.auth_token;
    if (!token) {
        return res.sendStatus(401); // Unauthorized
    }

    jwt.verify(token, process.env.JWT_SECRET, (err, authData) => {
        if (err) {
            return res.sendStatus(403); // Forbidden
        }
        req.authData = authData;
        next();
    });
}

// Middleware: confirm the authenticated user owns the subject in :id
function verifySubjectOwnership(req, res, next) {
    const subjectId = req.params.id;
    if (!subjectId) {
        return res.status(400).json({ error: 'Missing subject id' });
    }
    db.get(
        'SELECT id FROM subjects WHERE id = ? AND user_id = ?',
        [subjectId, req.authData.id],
        (err, row) => {
            if (err) return res.status(500).json({ error: err.message });
            if (!row) return res.status(404).json({ error: 'Subject not found' });
            next();
        }
    );
}

// Get current user session
app.get('/api/session', verifyToken, (req, res) => {
    // The verifyToken middleware has already validated the user.
    // We can send back some user data if needed.
    // Avoid sending sensitive data like the password hash.
    const sql = `SELECT id, firstname, lastname, email FROM users WHERE id = ?`;
    db.get(sql, [req.authData.id], (err, row) => {
        if (err || !row) {
            return res.status(404).json({"error": "User not found"});
        }
        res.json({
            "message": "success",
            "data": row
        });
    });
});

// Route for the account page
app.get('/account', (req, res) => {
    res.sendFile(path.join(__dirname, 'public', 'account.html'));
});

// Route for the subjects page
app.get('/subjects', (req, res) => {
    res.sendFile(path.join(__dirname, 'public', 'subjects.html'));
});

// Handle name change
app.post('/account/name', verifyToken, (req, res) => {
    const { firstname, lastname } = req.body;
    const sql = `UPDATE users SET firstname = ?, lastname = ? WHERE id = ?`;
    
    db.run(sql, [firstname, lastname, req.authData.id], function(err) {
        if (err) {
            res.status(400).json({"error": err.message});
            return;
        }
        res.json({"message": "success"});
    });
});

// Handle email change
app.post('/account/email', verifyToken, async (req, res) => {
    const { email } = req.body;
    const verificationCode = generateVerificationCode();
    const sql = `UPDATE users SET verification_code = ?, new_email = ? WHERE id = ?`;
    
    db.run(sql, [verificationCode, email, req.authData.id], async function(err) {
        if (err) {
            res.status(400).json({"error": err.message});
            return;
        }
        
        try {
            await transporter.sendMail({
                from: `"Lecturer" <${process.env.EMAIL_USER}>`,
                to: email,
                subject: "Verify your new email address",
                text: `Your verification code is: ${verificationCode}`,
                html: getEmailTemplate("Verify Your New Email", verificationCode)
            });
            res.json({ "message": "success" });
        } catch (emailError) {
            res.status(500).json({"error": "Failed to send verification email."});
        }
    });
});

// Handle new email verification
app.post('/account/email/verify', verifyToken, (req, res) => {
    const { otp } = req.body;
    const sql = `SELECT * FROM users WHERE id = ? AND verification_code = ?`;
    
    db.get(sql, [req.authData.id, otp], (err, row) => {
        if (err || !row) {
            res.status(400).json({"error": "Invalid verification code"});
            return;
        }

        const updateSql = `UPDATE users SET email = new_email, new_email = NULL, verification_code = NULL WHERE id = ?`;
        db.run(updateSql, [req.authData.id], function(err) {
            if (err) {
                res.status(400).json({"error": err.message});
                return;
            }
            res.json({"message": "success"});
        });
    });
});

// Handle password change
app.post('/account/password', verifyToken, (req, res) => {
    const { current_password, new_password } = req.body;
    const sql = `SELECT * FROM users WHERE id = ?`;
    
    db.get(sql, [req.authData.id], async (err, row) => {
        if (err || !row) {
            res.status(400).json({"error": "User not found"});
            return;
        }

        const match = await bcrypt.compare(current_password, row.password);
        if (match) {
            const salt = await bcrypt.genSalt(10);
            const hashedPassword = await bcrypt.hash(new_password, salt);
            const updateSql = `UPDATE users SET password = ? WHERE id = ?`;
            
            db.run(updateSql, [hashedPassword, req.authData.id], function(err) {
                if (err) {
                    res.status(400).json({"error": err.message});
                    return;
                }
                res.json({"message": "success"});
            });
        } else {
            res.status(400).json({"error": "Incorrect current password"});
        }
    });
});

// Get all subjects for the logged-in user
app.get('/api/subjects', verifyToken, (req, res) => {
    const sql = "SELECT * FROM subjects WHERE user_id = ?";
    db.all(sql, [req.authData.id], (err, rows) => {
        if (err) {
            res.status(400).json({"error":err.message});
            return;
        }
        res.json({
            "message":"success",
            "data":rows
        })
    });
});

// Create a new subject
app.post('/api/subjects', verifyToken, (req, res) => {
    const { name } = req.body;
    const sql = `INSERT INTO subjects (user_id, name) VALUES (?,?)`;
    
    db.run(sql, [req.authData.id, name], function(err) {
        if (err) {
            res.status(400).json({"error": err.message});
            return;
        }
        res.json({
            "message": "success",
            "data": { id: this.lastID }
        });
    });
});

// Delete a subject (cascades to conversations, documents, chat_history)
app.delete('/api/subjects/:id', verifyToken, verifySubjectOwnership, (req, res) => {
    const subjectId = req.params.id;
    // Delete in order: chat_history → documents → conversations → subject
    db.serialize(() => {
        db.run("DELETE FROM chat_history WHERE subject_id = ?", [subjectId]);
        db.run("DELETE FROM photos WHERE subject_id = ?", [subjectId]);
        db.run("DELETE FROM documents WHERE subject_id = ?", [subjectId]);
        db.run("DELETE FROM conversations WHERE subject_id = ?", [subjectId]);
        db.run("DELETE FROM subjects WHERE id = ?", [subjectId], async function(err) {
            if (err) return res.status(500).json({ error: err.message });
            // Clean up LanceDB data in Python backend
            try {
                await fetch(`${BACKEND_URL}/api/v1/subjects/${subjectId}`, {
                    method: 'DELETE',
                    headers: internalHeaders(),
                });
            } catch (e) { /* best-effort cleanup */ }
            res.json({ message: "success" });
        });
    });
});

// Rename a subject
app.put('/api/subjects/:id', verifyToken, verifySubjectOwnership, (req, res) => {
    const { name } = req.body;
    db.run("UPDATE subjects SET name = ? WHERE id = ? AND user_id = ?",
        [name, req.params.id, req.authData.id], function(err) {
            if (err) return res.status(500).json({ error: err.message });
            if (this.changes === 0) return res.status(404).json({ error: "Subject not found" });
            res.json({ message: "success" });
        });
});

// --- Conversations ---

// Get all conversations for a subject
app.get('/api/subjects/:id/conversations', verifyToken, verifySubjectOwnership, (req, res) => {
    const sql = "SELECT * FROM conversations WHERE subject_id = ? ORDER BY created_at DESC";
    db.all(sql, [req.params.id], (err, rows) => {
        if (err) return res.status(500).json({ error: err.message });
        res.json({ message: "success", data: rows });
    });
});

// Create a new conversation
app.post('/api/subjects/:id/conversations', verifyToken, verifySubjectOwnership, (req, res) => {
    const { name } = req.body;
    const sql = "INSERT INTO conversations (subject_id, name) VALUES (?, ?)";
    db.run(sql, [req.params.id, name || 'New Conversation'], function(err) {
        if (err) return res.status(500).json({ error: err.message });
        res.json({ message: "success", data: { id: this.lastID } });
    });
});

// Rename a conversation
app.put('/api/subjects/:id/conversations/:convId', verifyToken, verifySubjectOwnership, (req, res) => {
    const { name } = req.body;
    db.run("UPDATE conversations SET name = ? WHERE id = ? AND subject_id = ?",
        [name, req.params.convId, req.params.id], function(err) {
            if (err) return res.status(500).json({ error: err.message });
            if (this.changes === 0) return res.status(404).json({ error: "Conversation not found" });
            res.json({ message: "success" });
        });
});

// Delete a conversation (cascades chat + unlinks documents)
app.delete('/api/subjects/:id/conversations/:convId', verifyToken, verifySubjectOwnership, (req, res) => {
    const convId = req.params.convId;
    db.serialize(() => {
        db.run("DELETE FROM chat_history WHERE conversation_id = ?", [convId]);
        db.run("DELETE FROM photos WHERE conversation_id = ?", [convId]);
        db.run("UPDATE documents SET conversation_id = NULL WHERE conversation_id = ?", [convId]);
        db.run("DELETE FROM conversations WHERE id = ? AND subject_id = ?", [convId, req.params.id], function(err) {
            if (err) return res.status(500).json({ error: err.message });
            res.json({ message: "success" });
        });
    });
});

// Get documents for a specific conversation
app.get('/api/subjects/:id/conversations/:convId/documents', verifyToken, verifySubjectOwnership, (req, res) => {
    const sql = "SELECT * FROM documents WHERE conversation_id = ?";
    db.all(sql, [req.params.convId], (err, rows) => {
        if (err) return res.status(500).json({ error: err.message });
        res.json({ message: "success", data: rows });
    });
});

// Upload document to a conversation
app.post('/api/subjects/:id/conversations/:convId/documents', verifyToken, verifySubjectOwnership, handleUploadErrors(documentUpload.single('document')), (req, res) => {
    const { file } = req;
    if (!file) return res.status(400).json({ error: "Please upload a file" });

    const sql = "INSERT INTO documents (subject_id, conversation_id, file_name, file_path) VALUES (?,?,?,?)";
    const params = [req.params.id, req.params.convId, file.originalname, file.path];

    db.run(sql, params, async function(err) {
        if (err) return res.status(400).json({ error: err.message });
        const documentId = this.lastID;

        try {
            const form = new FormData();
            form.append('file', fs.createReadStream(file.path), file.originalname);
            const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${req.params.id}/documents`, {
                method: 'POST', body: form, headers: internalHeaders(form.getHeaders()),
            });
            if (!pythonResponse.ok) {
                console.error(`Python ingestion failed: ${await pythonResponse.text()}`);
                return res.status(500).json({ error: "Backend processing failed." });
            }
            res.json({ message: "success", data: { id: documentId } });
        } catch (error) {
            console.error('Error proxying to python backend for ingestion:', error);
            res.status(500).json({ error: "Failed to trigger backend processing." });
        }
    });
});

// Get chat history for a conversation
app.get('/api/subjects/:id/conversations/:convId/chathistory', verifyToken, verifySubjectOwnership, (req, res) => {
    const sql = "SELECT * FROM chat_history WHERE conversation_id = ? AND user_id = ? ORDER BY timestamp ASC";
    db.all(sql, [req.params.convId, req.authData.id], (err, rows) => {
        if (err) return res.status(500).json({ error: err.message });
        res.json({ message: "success", data: rows });
    });
});

// Save chat message to a conversation
app.post('/api/subjects/:id/conversations/:convId/chathistory', verifyToken, verifySubjectOwnership, (req, res) => {
    const { message, sender } = req.body;
    const sql = "INSERT INTO chat_history (subject_id, conversation_id, user_id, message, sender) VALUES (?,?,?,?,?)";
    db.run(sql, [req.params.id, req.params.convId, req.authData.id, message, sender], function(err) {
        if (err) return res.status(400).json({ error: err.message });
        res.json({ message: "success", data: { id: this.lastID } });
    });
});

// --- Photos ---

// Upload photo to a conversation
app.post('/api/subjects/:id/conversations/:convId/photos', verifyToken, verifySubjectOwnership, handleUploadErrors(photoUpload.single('photo')), async (req, res) => {
    const { file } = req;
    if (!file) return res.status(400).json({ error: "Please upload an image file" });

    try {
        // Proxy to Python backend for processing
        const form = new FormData();
        form.append('file', fs.createReadStream(file.path), file.originalname);
        const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${req.params.id}/photos`, {
            method: 'POST', body: form, headers: internalHeaders(form.getHeaders()),
        });

        if (!pythonResponse.ok) {
            const errText = await pythonResponse.text();
            console.error('Photo processing failed:', errText);
            fs.unlinkSync(file.path); // clean up temp file
            return res.status(400).json({ error: errText });
        }

        const result = await pythonResponse.json();

        // Insert into photos table
        const sql = `INSERT INTO photos (subject_id, conversation_id, original_filename, original_path, processed_path, thumbnail_path, metadata_json) VALUES (?,?,?,?,?,?,?)`;
        db.run(sql, [
            req.params.id,
            req.params.convId,
            result.original_filename,
            result.original_path,
            result.processed_path,
            result.thumbnail_path,
            JSON.stringify(result.metadata || {}),
        ], function(err) {
            // Clean up the multer temp file
            try { fs.unlinkSync(file.path); } catch (e) {}

            if (err) return res.status(500).json({ error: err.message });
            res.json({ message: "success", data: { id: this.lastID, thumbnail_path: result.thumbnail_path } });
        });

    } catch (error) {
        try { fs.unlinkSync(file.path); } catch (e) {}
        console.error('Error uploading photo:', error);
        res.status(500).json({ error: "Failed to process photo." });
    }
});

// List photos for a conversation
app.get('/api/subjects/:id/conversations/:convId/photos', verifyToken, verifySubjectOwnership, (req, res) => {
    const sql = "SELECT id, original_filename, thumbnail_path, uploaded_at FROM photos WHERE conversation_id = ? ORDER BY uploaded_at DESC";
    db.all(sql, [req.params.convId], (err, rows) => {
        if (err) return res.status(500).json({ error: err.message });
        res.json({ message: "success", data: rows });
    });
});

// Serve photo thumbnail
app.get('/api/subjects/:id/photos/:photoId/thumbnail', verifyToken, verifySubjectOwnership, (req, res) => {
    db.get("SELECT thumbnail_path FROM photos WHERE id = ? AND subject_id = ?", [req.params.photoId, req.params.id], (err, row) => {
        if (err) return res.status(500).json({ error: err.message });
        if (!row) return res.status(404).json({ error: "Photo not found" });
        const filePath = path.resolve(row.thumbnail_path);
        if (!fs.existsSync(filePath)) return res.status(404).json({ error: "Thumbnail file not found" });
        res.sendFile(filePath);
    });
});

// Serve full processed photo
app.get('/api/subjects/:id/photos/:photoId/file', verifyToken, verifySubjectOwnership, (req, res) => {
    db.get("SELECT processed_path, original_filename FROM photos WHERE id = ? AND subject_id = ?", [req.params.photoId, req.params.id], (err, row) => {
        if (err) return res.status(500).json({ error: err.message });
        if (!row) return res.status(404).json({ error: "Photo not found" });
        const filePath = path.resolve(row.processed_path);
        if (!fs.existsSync(filePath)) return res.status(404).json({ error: "Photo file not found" });
        res.sendFile(filePath);
    });
});

// Get all documents for a specific subject
app.get('/api/subjects/:id/documents', verifyToken, verifySubjectOwnership, (req, res) => {
    const sql = "SELECT * FROM documents WHERE subject_id = ?";
    db.all(sql, [req.params.id], (err, rows) => {
        if (err) {
            res.status(400).json({"error":err.message});
            return;
        }
        res.json({
            "message":"success",
            "data":rows
        })
    });
});

// Serve a document file
app.get('/api/subjects/:id/documents/:docId/file', verifyToken, verifySubjectOwnership, (req, res) => {
    const sql = "SELECT file_name, file_path FROM documents WHERE id = ? AND subject_id = ?";
    db.get(sql, [req.params.docId, req.params.id], (err, row) => {
        if (err) return res.status(500).json({ error: err.message });
        if (!row) return res.status(404).json({ error: "Document not found" });

        const filePath = path.resolve(row.file_path);
        if (!fs.existsSync(filePath)) {
            return res.status(404).json({ error: "File not found on disk" });
        }
        res.download(filePath, row.file_name);
    });
});

// Upload a new document to a subject
app.post('/api/subjects/:id/documents', verifyToken, verifySubjectOwnership, handleUploadErrors(documentUpload.single('document')), (req, res) => {
    const { file } = req;
    if (!file) {
        return res.status(400).json({"error": "Please upload a file"});
    }

    const sql = `INSERT INTO documents (subject_id, file_name, file_path) VALUES (?,?,?)`;
    const params = [req.params.id, file.originalname, file.path];

    db.run(sql, params, async function(err) {
        if (err) {
            res.status(400).json({"error": err.message});
            return;
        }

        const documentId = this.lastID;

        // Now, trigger ingestion in the Python backend
        try {
            const form = new FormData();
            form.append('file', fs.createReadStream(file.path), file.originalname);

            const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${req.params.id}/documents`, {
                method: 'POST',
                body: form,
                headers: internalHeaders(form.getHeaders()),
            });

            if (!pythonResponse.ok) {
                // If the python script fails, we might want to roll back the DB insert,
                // but for now, we'll just log the error and inform the client.
                console.error(`Python ingestion failed: ${await pythonResponse.text()}`);
                return res.status(500).json({ "error": "Backend processing failed." });
            }

            res.json({
                "message": "success",
                "data": { id: documentId }
            });

        } catch (error) {
            console.error('Error proxying to python backend for ingestion:', error);
            res.status(500).json({ "error": "Failed to trigger backend processing." });
        }
    });
});

// Get chat history for a subject
app.get('/api/subjects/:id/chathistory', verifyToken, verifySubjectOwnership, (req, res) => {
    const sql = "SELECT * FROM chat_history WHERE subject_id = ? AND user_id = ? ORDER BY timestamp ASC";
    db.all(sql, [req.params.id, req.authData.id], (err, rows) => {
        if (err) {
            res.status(400).json({"error":err.message});
            return;
        }
        res.json({
            "message":"success",
            "data":rows
        })
    });
});

// Save a new chat message
app.post('/api/subjects/:id/chathistory', verifyToken, verifySubjectOwnership, (req, res) => {
    const { message, sender } = req.body;
    const sql = `INSERT INTO chat_history (subject_id, user_id, message, sender) VALUES (?,?,?,?)`;
    const params = [req.params.id, req.authData.id, message, sender];

    db.run(sql, params, function(err) {
        if (err) {
            res.status(400).json({"error": err.message});
            return;
        }
        res.json({
            "message": "success",
            "data": { id: this.lastID }
        });
    });
});

// Proxy for optimized query
app.post('/api/subjects/:id/query/optimized', verifyToken, verifySubjectOwnership, async (req, res) => {
    const { id } = req.params;
    const { query, enable_semantic_cache, enable_multi_hop, photo_ids } = req.body;

    try {
        const requestBody = {
            text: query,
            features: {
                enable_semantic_cache: !!enable_semantic_cache,
                enable_multi_hop: !!enable_multi_hop,
            },
        };
        if (photo_ids && photo_ids.length > 0) {
            requestBody.photo_ids = photo_ids;
        }

        const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${id}/query`, {
            method: 'POST',
            headers: internalHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify(requestBody),
        });

        if (!pythonResponse.ok) {
            throw new Error(`HTTP error! status: ${pythonResponse.status}`);
        }

        res.setHeader('Content-Type', 'text/event-stream');
        pythonResponse.body.pipe(res);

    } catch (error) {
        console.error('Error proxying to python backend:', error);
        res.status(500).json({ "error": "Failed to query the backend." });
    }
});

// Proxy for feedback submission
app.post('/api/subjects/:id/feedback', verifyToken, verifySubjectOwnership, async (req, res) => {
    const { id } = req.params;
    try {
        const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${id}/feedback`, {
            method: 'POST',
            headers: internalHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify(req.body),
        });
        if (!pythonResponse.ok) {
            throw new Error(`HTTP error! status: ${pythonResponse.status}`);
        }
        const data = await pythonResponse.json();
        res.json(data);
    } catch (error) {
        console.error('Error proxying feedback:', error);
        res.status(500).json({ "error": "Failed to submit feedback." });
    }
});

// Admin proxy routes
app.get('/api/subjects/:id/feedback', verifyToken, verifySubjectOwnership, async (req, res) => {
    try {
        const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${req.params.id}/feedback`, { headers: internalHeaders() });
        if (!pythonResponse.ok) throw new Error(`HTTP error! status: ${pythonResponse.status}`);
        res.json(await pythonResponse.json());
    } catch (error) {
        res.status(500).json({ "error": "Failed to get feedback summary." });
    }
});

app.post('/api/subjects/:id/maintenance', verifyToken, verifySubjectOwnership, async (req, res) => {
    try {
        const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${req.params.id}/maintenance`, { method: 'POST', headers: internalHeaders() });
        if (!pythonResponse.ok) throw new Error(`HTTP error! status: ${pythonResponse.status}`);
        res.json(await pythonResponse.json());
    } catch (error) {
        res.status(500).json({ "error": "Failed to run maintenance." });
    }
});

app.delete('/api/subjects/:id/cache', verifyToken, verifySubjectOwnership, async (req, res) => {
    try {
        const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${req.params.id}/cache`, { method: 'DELETE', headers: internalHeaders() });
        if (!pythonResponse.ok) throw new Error(`HTTP error! status: ${pythonResponse.status}`);
        res.json(await pythonResponse.json());
    } catch (error) {
        res.status(500).json({ "error": "Failed to invalidate cache." });
    }
});

app.post('/api/subjects/:id/cache/evict', verifyToken, verifySubjectOwnership, async (req, res) => {
    try {
        const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${req.params.id}/cache/evict`, { method: 'POST', headers: internalHeaders() });
        if (!pythonResponse.ok) throw new Error(`HTTP error! status: ${pythonResponse.status}`);
        res.json(await pythonResponse.json());
    } catch (error) {
        res.status(500).json({ "error": "Failed to evict cache." });
    }
});

// Serve graph visualization page
app.get('/graph', (req, res) => {
    res.sendFile(path.join(__dirname, 'public', 'graph.html'));
});

// Proxy: graph data for visualization
app.get('/api/subjects/:id/graph', verifyToken, verifySubjectOwnership, async (req, res) => {
    try {
        const pythonResponse = await fetch(`${BACKEND_URL}/api/v1/subjects/${req.params.id}/graph`, { headers: internalHeaders() });
        if (!pythonResponse.ok) throw new Error(`HTTP error! status: ${pythonResponse.status}`);
        res.json(await pythonResponse.json());
    } catch (error) {
        res.json({ nodes: [], edges: [], communities: 0, stats: { concepts: 0, edges: 0, communities: 0, documents: 0, chunks: 0 } });
    }
});

// Serve admin page
app.get('/admin', verifyToken, (req, res) => {
    res.sendFile(path.join(__dirname, 'public', 'admin.html'));
});

app.listen(port, () => {
  console.log(`Server listening at http://localhost:${port}`);
  // Initialize the database
  require('./database.js');
});
