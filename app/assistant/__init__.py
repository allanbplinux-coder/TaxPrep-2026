"""100% offline local IRS AI Assistant (FTS5 RAG + live Form 1040 diagnostics)."""
from app.assistant.engine import (
    ask_tax_assistant,
    get_assistant_meta,
    get_assistant_suggestions,
    reset_assistant_index,
)

__all__ = [
    "ask_tax_assistant",
    "get_assistant_meta",
    "get_assistant_suggestions",
    "reset_assistant_index",
]
