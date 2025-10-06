from pydantic_ai import Agent, RunContext
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider

from backend.utils.chatStreamer import stream_chat_response
from fastapi.responses import StreamingResponse

import os
import dotenv

dotenv.load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY environment variable not set")

provider = GoogleProvider(api_key=GEMINI_API_KEY)
model = GoogleModel("gemini-2.0-flash", provider=provider)

agent = Agent(
    model=model,
    output_type=str,
    system_prompt="You are a helpful assistant. Answer as concisely as possible."
)

def answer_question(question: str) -> StreamingResponse:
    return StreamingResponse(
        stream_chat_response(agent, question),
        media_type="text/event-stream"
    )
