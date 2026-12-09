"""Readers for office documents, mail and structured files."""

from omni.readers.mail import Attachment, MailError, MailMessage, read_eml, write_eml
from omni.readers.ooxml import (
    Comment,
    DocumentOutline,
    Paragraph,
    ReaderError,
    Run,
    TableBlock,
    read_document,
    read_docx,
    read_pptx,
)

__all__ = [
    "Attachment",
    "Comment",
    "DocumentOutline",
    "MailError",
    "MailMessage",
    "Paragraph",
    "ReaderError",
    "Run",
    "TableBlock",
    "read_document",
    "read_docx",
    "read_eml",
    "read_pptx",
    "write_eml",
]
