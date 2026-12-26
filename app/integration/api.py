"""الواجهة العامة لسياق integration (C19، S11): ما يستورده غيره من السياقات."""

from app.integration.file_import import (
    CAPABILITY,
    IMPORTED_ACTION,
    REJECTED_ACTION,
    CapabilityGate,
    FileImport,
    ImportResult,
    Inspected,
    RejectedAttachment,
    inspect,
    read_book,
    read_tables,
    read_text,
)
from app.integration.pdf import page_texts as pdf_page_texts
from app.integration.port import (
    MESSAGES,
    Connector,
    ConnectorError,
    ConnectorRefused,
    FileRejected,
    ImportLimits,
)
from app.integration.sources import scan as _scan
from app.integration.sources.record import names as source_names
from app.integration.store import (
    FILES_DIR_ENV,
    AbsentFileStore,
    FileStore,
    ImportedFile,
    ImportedFileNotFound,
    file_lock,
)
from app.integration.tables import Book, Cell, Table

SOURCES_QUEUE = _scan.QUEUE
"""طابور جرد المصادر. تسجيل النوع هنا يعرّفه لكل عملية: ``api`` يدرجه، والعامل القائم يدفن ميته ولا
يحجزه."""

__all__ = [
    "SOURCES_QUEUE",
    "file_lock",
    "source_names",
    "AbsentFileStore",
    "Book",
    "CAPABILITY",
    "FILES_DIR_ENV",
    "IMPORTED_ACTION",
    "MESSAGES",
    "REJECTED_ACTION",
    "CapabilityGate",
    "Cell",
    "Connector",
    "ConnectorError",
    "ConnectorRefused",
    "FileImport",
    "FileRejected",
    "FileStore",
    "ImportLimits",
    "ImportResult",
    "ImportedFile",
    "ImportedFileNotFound",
    "Inspected",
    "RejectedAttachment",
    "Table",
    "inspect",
    "pdf_page_texts",
    "read_book",
    "read_tables",
    "read_text",
]
