from pydantic import BaseModel


class Message(BaseModel):
    role: str          # "system", "user", "assistant", "tool"
    content: str


class ChatRequest(BaseModel):
    message: str | None = None          # single message (backward compatibility)
    messages: list[Message] | None = None  # full chat history (preferred)


class ChatResponse(BaseModel):
    response: str
    pending_deletions: list[str] | None = None
    pending_grouping: dict | None = None