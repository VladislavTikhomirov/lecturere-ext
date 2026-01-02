import lancedb
from sentence_transformers import SentenceTransformer
import ollama
import time

def get_llm_response(query: str, search_results: list[dict]):
    """
    Generates a response from the LLM based on the query and search results.
    """
    context = "\n".join([result['text'] for result in search_results])
    
    prompt = f"""
Use the following context to answer the question at the end. 
If you don't know the answer, just say that you don't know, don't try to make up an answer.

Context:
{context}

Question: {query}

Helpful Answer:"""

    print(f"[{time.time()}] Generating response from Ollama...")
    response = ollama.chat(
        model='gemma3:4b',
        messages=[{'role': 'user', 'content': prompt}],
        stream=True
    )
    
    for chunk in response:
        yield chunk['message']['content']

def query_and_get_answer(query: str):
    """
    Searches the vector database for a given query and returns an answer from the LLM.
    """
    print(f"[{time.time()}] Starting query processing...")
    
    model = SentenceTransformer('all-MiniLM-L6-v2')
    
    print(f"[{time.time()}] Encoding query...")
    query_embedding = model.encode(query)
    print(f"[{time.time()}] Query encoded.")

    db = lancedb.connect("backend/lance.db")
    table = db.open_table("documents")

    print(f"[{time.time()}] Searching database...")
    results = table.search(query_embedding).limit(5).to_list()
    print(f"[{time.time()}] Database search complete.")
    
    print(f"[{time.time()}] Returning stream to FastAPI...")
    return get_llm_response(query, results)
