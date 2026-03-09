import os
from dotenv import load_dotenv

# 1. Load the variables from the .env file
load_dotenv()

# 2. Fetch the Tavily API key
tavily_key = os.getenv("TAVILY_API_KEY")

# 3. Test that it worked (Optional: delete this line later so you don't leak your key in your logs!)
print(f"My key is: {tavily_key}")