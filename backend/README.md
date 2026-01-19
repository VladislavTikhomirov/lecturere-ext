# Lecturer Backend

This directory contains the Python-based backend for the Lecturer extension.

## Running the server

1.  **Install dependencies:**
    ```bash
    pip install -r requirements.txt
    ```

2.  **Run the server:**
    ```bash
    cd backend
    uvicorn main:app --reload
    ```
    look at open servers:
    lsof -ti :8000  

    kill server: 
    kill -9 57243 57245 

  super c to kill whilst running.
  
    rm -rf backend/lance.db 


The server will be running at `http://127.0.0.1:8000`.
