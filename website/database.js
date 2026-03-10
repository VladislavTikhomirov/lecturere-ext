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
            message TEXT NOT NULL,
            sender TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (subject_id) REFERENCES subjects(id),
            FOREIGN KEY (user_id) REFERENCES users(id)
            )`,
        (err) => {
            if (err) {
                // Table already created
            }else{
                console.log('Table chat_history created');
            }
        });
    }
});


module.exports = db;
