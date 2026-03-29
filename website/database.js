const sqlite3 = require('sqlite3').verbose();

const DBSOURCE = "db.sqlite";

let db = new sqlite3.Database(DBSOURCE, (err) => {
    if (err) {
      // Cannot open database
      console.error(err.message)
      throw err
    }else{
        console.log('Connected to the SQLite database.');
        db.run('PRAGMA foreign_keys = ON;');
        db.run(`CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            firstname text, 
            lastname text, 
            email text UNIQUE, 
            password text, 
            marketing integer,
            is_verified integer DEFAULT 0,
            verification_code text,
            new_email text,
            CONSTRAINT email_unique UNIQUE (email)
            )`,
        (err) => {
            if (err) {
                // Table already created
            }else{
                // Table just created, creating some rows
                console.log('Table users created');
            }
        });

        db.run(`CREATE TABLE subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            name TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
            )`,
        (err) => {
            if (err) {
                // Table already created
            }else{
                console.log('Table subjects created');
            }
        });

        db.run(`CREATE TABLE documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id INTEGER,
            file_name TEXT NOT NULL,
            file_path TEXT NOT NULL,
            uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (subject_id) REFERENCES subjects(id)
            )`,
        (err) => {
            if (err) {
                // Table already created
            }else{
                console.log('Table documents created');
            }
        });

        db.run(`CREATE TABLE chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id INTEGER,
            user_id INTEGER,
            conversation_id INTEGER,
            message TEXT NOT NULL,
            sender TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (subject_id) REFERENCES subjects(id),
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (conversation_id) REFERENCES conversations(id)
            )`,
        (err) => {
            if (err) {
                // Table already created
            }else{
                console.log('Table chat_history created');
            }
        });

        db.run(`CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            )`,
        (err) => {
            if (err) {
                // Table already created
            }else{
                console.log('Table conversations created');
            }
        });

        db.run(`CREATE TABLE IF NOT EXISTS photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id INTEGER NOT NULL,
            conversation_id INTEGER,
            original_filename TEXT NOT NULL,
            original_path TEXT NOT NULL,
            processed_path TEXT NOT NULL,
            thumbnail_path TEXT NOT NULL,
            metadata_json TEXT DEFAULT '{}',
            uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE SET NULL
            )`,
        (err) => {
            if (err) {
                // Table already created
            }else{
                console.log('Table photos created');
            }
        });

        // Migration: add conversation_id to existing tables if missing
        db.run(`ALTER TABLE documents ADD COLUMN conversation_id INTEGER REFERENCES conversations(id)`, (err) => {});
        db.run(`ALTER TABLE chat_history ADD COLUMN conversation_id INTEGER REFERENCES conversations(id)`, (err) => {});
    }
});


module.exports = db;
