import asyncio
import json
import logging
import os
import platform
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.query_tools import (
    get_unused_folders,
    group_files,
    list_duplicates,
    search_metadata,
    search_semantic,
)

logger = logging.getLogger(__name__)

# Expose Ollama chat endpoint URL
OLLAMA_CHAT_URL = settings.ollama_url.replace("/generate", "/chat")

# System prompt template — {system_context} is filled at runtime with
# the user's OS, home directory, and registered scan roots.
SYSTEM_PROMPT_TEMPLATE = """You are FOLM, an AI-powered knowledge operating system that runs locally on the user's computer.
You have direct read-only access to their filesystem index (PostgreSQL for metadata and Qdrant for semantic content).

SYSTEM CONTEXT (use this for folder paths — DO NOT guess paths):
{system_context}

CRITICAL INSTRUCTIONS:
1. Always base your response strictly on the tool execution results provided.
2. If the user asks a question that requires searching files/folders, ALWAYS use one of the tools. Do not guess.
3. Once you call a tool and receive the results in a 'tool' message, synthesize the final answer for the user based on those results.
4. Do NOT treat the tool results as if the user pasted them. The tool results are search results that YOU requested.
5. If the user asked you to 'list' or 'find' files, and the tool returned a list of files, list those files directly in your answer.
6. When listing files, always use absolute paths.
7. Be direct, helpful, and concise. Avoid conversational fluff.
8. When the user mentions common folder names like 'Downloads', 'Documents', 'Desktop', resolve them using the home directory shown above.
9. For duplicate detection queries, ALWAYS use list_duplicates — NOT search_metadata.
10. For grouping queries (e.g. 'group my files by type'), use group_files.
11. When the user asks to move, group, collect, or organize files into a folder (e.g. 'group all big data pdfs in a folder named BIG_Data'), ALWAYS use group_files_natively to prepare the move.
"""


def _build_system_prompt(db: Session) -> str:
    """Build the system prompt with dynamic OS and scan root context."""
    home = str(Path.home())
    os_name = platform.system()  # 'Windows', 'Linux', 'Darwin'

    # Fetch registered scan roots from DB
    from app.database.models.scan_root import ScanRoot
    roots = db.query(ScanRoot).filter(ScanRoot.enabled == True).all()  # noqa: E712
    root_paths = [r.path for r in roots] if roots else ["(no folders registered yet)"]

    context_lines = [
        f"Operating System: {os_name}",
        f"User Home Directory: {home}",
        f"Common folders: Downloads={home}\\Downloads, Documents={home}\\Documents, Desktop={home}\\Desktop",
        f"Registered scan roots: {', '.join(root_paths)}",
    ]

    return SYSTEM_PROMPT_TEMPLATE.format(system_context="\n".join(context_lines))

# JSON schema definitions of the tools we expose to Ollama
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_semantic",
            "description": "Search document contents semantically using Qdrant vector similarity. Best for finding files based on meaning, concepts, or textual contents (e.g. 'explain oauth implementation', 'kubernetes notes').",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query to match content against."
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Number of results to retrieve (default 5).",
                        "default": 5
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_metadata",
            "description": "Search files by metadata properties. Best for queries filtering by name pattern, extensions, folder location, size range, or modification dates (e.g. 'find all PDFs in Downloads', 'python files modified today').",
            "parameters": {
                "type": "object",
                "properties": {
                    "name_pattern": {
                        "type": "string",
                        "description": "Sub-string pattern to match file names (case-insensitive)."
                    },
                    "extension": {
                        "type": "string",
                        "description": "File extension without dot (e.g., 'pdf', 'docx', 'py')."
                    },
                    "folder_path": {
                        "type": "string",
                        "description": "Absolute path to a folder to restrict the search to (e.g., 'C:/Users/name/Downloads'). Only files under this folder will be returned."
                    },
                    "min_size": {
                        "type": "integer",
                        "description": "Minimum file size in bytes."
                    },
                    "max_size": {
                        "type": "integer",
                        "description": "Maximum file size in bytes."
                    },
                    "modified_after": {
                        "type": "string",
                        "description": "ISO format date string (e.g. '2026-07-08T00:00:00'). Only matches files modified after this time."
                    },
                    "modified_before": {
                        "type": "string",
                        "description": "ISO format date string (e.g. '2026-07-08T23:59:59'). Only matches files modified before this time."
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_duplicates",
            "description": "Find groups of duplicate files by matching their content hash (SHA-256). Used for duplicate detection queries (e.g., 'show duplicate files', 'find duplicate PDFs in Downloads'). Supports optional folder and extension filters.",
            "parameters": {
                "type": "object",
                "properties": {
                    "folder_path": {
                        "type": "string",
                        "description": "Absolute path to a folder to restrict duplicate search to (e.g., 'C:/Users/name/Downloads'). Only files under this folder will be considered."
                    },
                    "extension": {
                        "type": "string",
                        "description": "File extension without dot to filter by (e.g., 'pdf', 'docx'). Only duplicates of this file type will be returned."
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_unused_folders",
            "description": "Find folders that have not been accessed (meaning no file inside them has been opened/accessed) for N days. Used for cleanup queries (e.g., 'unused folders in a year').",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "description": "Number of days since last access (default 365).",
                        "default": 365
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "group_files",
            "description": "Group files by a chosen criterion and return summary counts with sample file lists. Use for queries like 'group my files by type', 'what kinds of files are in Documents', 'break down my Downloads by size'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "group_by": {
                        "type": "string",
                        "description": "Criterion to group by. Must be one of: 'extension' (by file type), 'folder' (by parent directory), 'size' (by size bucket), 'month' (by modification month).",
                        "enum": ["extension", "folder", "size", "month"]
                    },
                    "folder_path": {
                        "type": "string",
                        "description": "Absolute path to restrict grouping to files under this folder."
                    },
                    "extension": {
                        "type": "string",
                        "description": "File extension without dot to filter by (e.g., 'pdf')."
                    }
                },
                "required": ["group_by"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "delete_files",
            "description": "Delete a list of files from the system. Use this only when the user explicitly requests to delete or remove specific files.",
            "parameters": {
                "type": "object",
                "properties": {
                    "paths": {
                        "type": "array",
                        "items": {
                            "type": "string"
                        },
                        "description": "List of absolute file paths to delete."
                    }
                },
                "required": ["paths"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "group_files_natively",
            "description": "Group a list of files by moving them into a target destination folder on the user's computer. Use this when the user asks to 'group', 'move', 'organize', or 'collect' files in a specific folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "paths": {
                        "type": "array",
                        "items": {
                            "type": "string"
                        },
                        "description": "List of absolute file paths to move."
                    },
                    "target_folder": {
                        "type": "string",
                        "description": "The absolute destination folder path where the files should be moved (e.g., 'C:/Users/name/Downloads/BIG_Data')."
                    }
                },
                "required": ["paths", "target_folder"]
            }
        }
    }
]


# Timeout for Ollama requests — 300s accommodates cold starts where the
# model has to be loaded into GPU/CPU memory for the first time.
OLLAMA_TIMEOUT = 300.0


async def generate_response(prompt: str) -> str:
    """Legacy endpoint placeholder — does not use tools."""
    payload = {
        "model": settings.ollama_model,
        "prompt": prompt,
        "stream": False,
    }
    async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT, trust_env=False) as client:
        response = await client.post(settings.ollama_url, json=payload)
        response.raise_for_status()
        return response.json()["response"]


async def generate_chat_response(
    messages: list[dict[str, str]],
    db: Session,
) -> tuple[str, list[str], dict | None]:
    """
    Generate a response from Qwen using the chat model and supporting tool execution.
    Runs the agent loop:
      1. Send messages + tools to Ollama
      2. If Ollama requests a tool call, run the Python function with DB context
      3. Append tool responses and call Ollama again.
      4. Repeat if the model requests more tool calls (max 5 iterations).
    """
    # Build initial message stack with system prompt first if not present
    message_stack = list(messages)
    if not any(m["role"] == "system" for m in message_stack):
        system_prompt = _build_system_prompt(db)
        message_stack.insert(0, {"role": "system", "content": system_prompt})

    logger.info(f"[Ollama Chat] Triggering chat request with {len(message_stack)} messages")

    # Run the loop up to 5 times to handle multi-step tools or retry loops
    for turn in range(5):
        payload = {
            "model": settings.ollama_model,
            "messages": message_stack,
            "stream": False,
        }
        # Only pass tools on the first few turns to prevent infinite loops
        if turn < 3:
            payload["tools"] = TOOLS

        res_data = await _call_ollama_with_retry(payload)

        assistant_message = res_data["message"]
        tool_calls = assistant_message.get("tool_calls")

        if not tool_calls:
            # Model returned final text answer — exit loop
            return assistant_message["content"], [], None

        logger.info(f"[Ollama Agent] Turn {turn}: Model requested {len(tool_calls)} tool call(s)")
        
        # Append assistant's tool call request to the message list
        message_stack.append(assistant_message)

        for tc in tool_calls:
            func_name = tc["function"]["name"]
            args = tc["function"]["arguments"] or {}
            
            logger.info(f"[Ollama Agent] Executing tool '{func_name}' with args {args}")

            # Match and execute the Python function
            tool_output: Any = None
            try:
                if func_name == "search_semantic":
                    tool_output = search_semantic(
                        query=args.get("query"),
                        limit=args.get("limit", 5),
                        db=db,
                    )
                elif func_name == "search_metadata":
                    # Convert single string or list argument to format required
                    name_pattern = args.get("name_pattern")
                    if isinstance(name_pattern, list):
                        name_pattern = " ".join(name_pattern)
                    
                    tool_output = search_metadata(
                        name_pattern=name_pattern,
                        extension=args.get("extension"),
                        folder_path=args.get("folder_path"),
                        min_size=args.get("min_size"),
                        max_size=args.get("max_size"),
                        modified_after=args.get("modified_after"),
                        modified_before=args.get("modified_before"),
                        db=db,
                    )
                elif func_name == "list_duplicates":
                    tool_output = list_duplicates(
                        folder_path=args.get("folder_path"),
                        extension=args.get("extension"),
                        db=db,
                    )
                elif func_name == "get_unused_folders":
                    tool_output = get_unused_folders(
                        days=args.get("days", 365),
                        db=db,
                    )
                elif func_name == "group_files":
                    tool_output = group_files(
                        group_by=args.get("group_by", "extension"),
                        folder_path=args.get("folder_path"),
                        extension=args.get("extension"),
                        db=db,
                    )
                elif func_name == "delete_files":
                    paths = args.get("paths", [])
                    return "I have prepared the deletion of these files. Please confirm or cancel the deletion in the UI card below.", paths, None
                elif func_name == "group_files_natively":
                    paths = args.get("paths", [])
                    target_folder = args.get("target_folder", "")
                    return f"I have prepared the grouping of {len(paths)} files into the folder '{target_folder}'. Please confirm or cancel the grouping in the UI card below.", [], {"paths": paths, "target_folder": target_folder}
                else:
                    tool_output = {"error": f"Unknown tool name: {func_name}"}
            except Exception as exc:
                logger.error(f"Tool execution failed: {func_name}: {exc}", exc_info=True)
                tool_output = {"error": str(exc)}

            # Append the tool result back into messages list
            message_stack.append({
                "role": "tool",
                "name": func_name,
                "content": json.dumps(tool_output),
            })

    # If we run out of iterations, return the last content
    return assistant_message.get("content", "Error: Agent reached maximum reasoning turns."), [], None


async def _call_ollama_with_retry(payload: dict, max_retries: int = 1) -> dict:
    """
    Call the Ollama chat endpoint with a retry on timeout.
    On a cold start, the model may take a long time to load; if the first
    attempt times out we wait briefly and try once more (the model should
    be loaded by then).
    """
    last_exc: Exception | None = None
    for attempt in range(1 + max_retries):
        try:
            async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT, trust_env=False) as client:
                response = await client.post(OLLAMA_CHAT_URL, json=payload)
                response.raise_for_status()
                return response.json()
        except httpx.TimeoutException as exc:
            last_exc = exc
            if attempt < max_retries:
                logger.warning(
                    f"[Ollama Chat] Request timed out (attempt {attempt + 1}), "
                    f"retrying in 5s — the model may still be loading..."
                )
                await asyncio.sleep(5)
            else:
                logger.error("[Ollama Chat] Request timed out after all retries.")
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Ollama returned HTTP {exc.response.status_code}. "
                f"Make sure Ollama is running and the model '{payload.get('model')}' is available."
            ) from exc

    raise RuntimeError(
        "The AI model is taking too long to respond — it may still be loading into memory. "
        "Please wait a moment and try again."
    ) from last_exc