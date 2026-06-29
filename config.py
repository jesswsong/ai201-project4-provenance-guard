import os
from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
MODEL = "llama-3.3-70b-versatile"
LOG_PATH = "logs/audit.jsonl"
RATE_LIMIT = "10 per minute"
