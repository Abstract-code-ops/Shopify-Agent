from fastapi import APIRouter
from backend.utils.agents import answer_question

router = APIRouter()

@router.get("/stream_chat", summary="Stream chat response")
async def stream_chat(prompt: str):
    return answer_question(prompt)
