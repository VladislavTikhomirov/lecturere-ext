import ollama
import time

print(f"[{time.time()}] Starting Ollama stream test...")

try:
    response = ollama.chat(
        model='gemma3:4b',
        messages=[{'role': 'user', 'content': 'Why is the sky blue?'}],
        stream=True
    )

    print(f"[{time.time()}] Got response object from ollama.chat. Iterating over chunks...")

    for i, chunk in enumerate(response):
        print(f"--- Chunk {i} \
---")
        print(chunk['message']['content'], end="", flush=True)
    
    print(f"\n[{time.time()}] Stream test finished successfully.")

except Exception as e:
    print(f"\n[{time.time()}] An error occurred: {e}")


