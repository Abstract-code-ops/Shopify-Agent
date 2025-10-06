import json
from pydantic_ai import (
    Agent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    UserPromptPart,
    TextPart,
    UnexpectedModelBehavior
)

from datetime import datetime
from typing_extensions import Literal, TypedDict


class ChatMessage(TypedDict):
    role: Literal["user", "assistant"]
    timestamp: str
    content: str

def to_chat_message(message: ModelMessage) -> ChatMessage:

    first_part = message.parts[0]

    if isinstance(message, ModelRequest):
        if isinstance(first_part, UserPromptPart):
            assert isinstance(first_part.content, str)
            return ChatMessage(
                role="user",
                timestamp=datetime.now().isoformat(),
                content=first_part.content
            )
    elif isinstance(message, ModelResponse):
        if isinstance(first_part, TextPart):
            assert isinstance(first_part.content, str)
            return ChatMessage(
                role="assistant",
                timestamp=datetime.now().isoformat(),
                content=first_part.content
            )
    raise UnexpectedModelBehavior(f"Unexpected message part type: {type(first_part)}")
    
async def stream_chat_response(agent: Agent, user_message: str):

    async with agent.run_stream(user_message) as result:
        async for text in result.stream_text(delta=True):
            m = ModelResponse(parts=[TextPart(text)], timestamp=result.timestamp())
            print(f"\nYielding message:\n {m}")
            yield (f"data: {json.dumps(to_chat_message(m))}\n\n").encode('utf-8') + b'\n'

    # Send a special message to signal the end of the stream
    yield (f"data: [DONE]\n\n").encode('utf-8')