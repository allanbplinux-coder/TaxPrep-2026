"""Local document vault and offline IRS form parser."""
from .parser import ParsedDocumentResult, parse_tax_document
from .vault import (
    StoredFileInfo,
    delete_vault_file,
    migrate_vault_file_to_encrypted,
    read_vault_file_bytes,
    store_file_in_vault,
    write_vault_file_bytes,
)

__all__ = [
    "ParsedDocumentResult",
    "StoredFileInfo",
    "delete_vault_file",
    "migrate_vault_file_to_encrypted",
    "parse_tax_document",
    "read_vault_file_bytes",
    "store_file_in_vault",
    "write_vault_file_bytes",
]
