from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.database.session import get_db
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.ollama_service import generate_chat_response

router = APIRouter(prefix="/chat", tags=["Chat"])


class ConfirmDeleteRequest(BaseModel):
    paths: list[str]


class ConfirmGroupRequest(BaseModel):
    paths: list[str]
    target_folder: str


@router.post("", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
) -> ChatResponse:
    """
    Chat endpoint for natural language query interface.
    Supports either single query or conversation history. Exposes system tools to the LLM.
    """
    messages = []
    if request.messages:
        messages = [{"role": m.role, "content": m.content} for m in request.messages]
    elif request.message:
        messages = [{"role": "user", "content": request.message}]
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either 'message' or 'messages' must be provided.",
        )

    try:
        answer, pending_deletions, pending_grouping = await generate_chat_response(messages=messages, db=db)
        return ChatResponse(response=answer, pending_deletions=pending_deletions, pending_grouping=pending_grouping)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post("/confirm-delete")
async def confirm_delete(
    request: ConfirmDeleteRequest,
    db: Session = Depends(get_db),
):
    from app.services.query_tools import delete_files_from_disk_and_db
    try:
        result = delete_files_from_disk_and_db(paths=request.paths, db=db)
        return result
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post("/confirm-group")
async def confirm_group(
    request: ConfirmGroupRequest,
    db: Session = Depends(get_db),
):
    from app.services.query_tools import group_files_on_disk_and_db
    try:
        result = group_files_on_disk_and_db(
            paths=request.paths,
            target_folder=request.target_folder,
            db=db
        )
        return result
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc