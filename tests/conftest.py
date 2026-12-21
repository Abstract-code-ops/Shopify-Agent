import os
import sys

# Modules read config at import time; give them harmless values.
os.environ.setdefault("GEMINI_API_KEY", "test-key")
os.environ.setdefault("SHOPIFY_API_SECRET", "test-secret")
os.environ.setdefault("TRACE_LOG", "")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
