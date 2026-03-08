const express = require('express');
const path = require('path');
const db = require('./database.js');
const bcrypt = require('bcrypt');
const nodemailer = require('nodemailer');
require('dotenv').config();

const app = express();
const port = 3000;

app.use(express.static('public'));
app.use(express.json());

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
app.post('/register', async (req, res) => {
    const { firstname, lastname, email, password, marketing } = req.body;
    const salt = await bcrypt.genSalt(10);
    const hashedPassword = await bcrypt.hash(password, salt);
    const verificationCode = Math.random().toString(36).substring(2, 8).toUpperCase();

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
            console.error(emailError);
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
            }).catch(emailError => console.error("Failed to send thank you email:", emailError));

            res.json({"message": "success"});
        });
    });
});

// Handle forgot password
app.post('/forgot-password', async (req, res) => {
    const { email } = req.body;
    const verificationCode = Math.random().toString(36).substring(2, 8).toUpperCase();
    const sql = `UPDATE users SET verification_code = ? WHERE email = ?`;
    
    db.run(sql, [verificationCode, email], async function(err) {
        if (err || this.changes === 0) {
            res.status(400).json({"error": "Email not found"});
            return;
        }
        
        try {
            await transporter.sendMail({
                from: `"Lecturer" <${process.env.EMAIL_USER}>`,
                to: email,
                subject: "Password Reset Code",
                text: `Your password reset code is: ${verificationCode}`,
                html: getEmailTemplate("Password Reset", verificationCode)
            });
            res.json({ "message": "success" });
        } catch (emailError) {
            console.error(emailError);
            res.status(500).json({"error": "Failed to send password reset email."});
        }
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
app.post('/login', (req, res) => {
    const { email, password } = req.body;
    const sql = `SELECT * FROM users WHERE email = ?`;
    
    db.get(sql, [email], async (err, row) => {
        if (err || !row) {
            res.status(400).json({"error": "Invalid email or password"});
            return;
        }

        if (!row.is_verified) {
            res.status(401).json({"error": "Please verify your email before logging in."});
            return;
        }

        const match = await bcrypt.compare(password, row.password);
        if (match) {
            res.json({"message": "success"});
        } else {
            res.status(400).json({"error": "Invalid email or password"});
        }
    });
});

// Debug route to get all users
app.get('/users', (req, res) => {
    const sql = "select * from users";
    db.all(sql, [], (err, rows) => {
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


app.listen(port, () => {
  console.log(`Server listening at http://localhost:${port}`);
  // Initialize the database
  require('./database.js');
});
