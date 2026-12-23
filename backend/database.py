import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = BASE_DIR / "storage"
UPLOADS_DIR = STORAGE_DIR / "uploads"
DB_PATH = STORAGE_DIR / "campusgpt.db"


def ensure_storage_dirs() -> None:
    """Create storage folders if they do not exist."""
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


def get_connection() -> sqlite3.Connection:
    """Return a SQLite connection with foreign keys enabled."""
    ensure_storage_dirs()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def hash_password(password: str) -> str:
    """Create a SHA-256 hash for basic admin password storage."""
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def init_db() -> None:
    """Initialize SQLite tables and seed a default admin account."""
    conn = get_connection()
    try:
        cursor = conn.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                filename TEXT NOT NULL,
                page_count INTEGER NOT NULL,
                chunk_count INTEGER NOT NULL,
                uploaded_at TEXT NOT NULL
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL,
                page_number INTEGER NOT NULL,
                content TEXT NOT NULL,
                embedding BLOB NOT NULL,
                FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
            )
            """
        )

        # Seed default admin account: admin / admin123
        cursor.execute("SELECT id FROM admins WHERE username = ?", ("admin",))
        if cursor.fetchone() is None:
            cursor.execute(
                "INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                ("admin", hash_password("admin123")),
            )

        conn.commit()
    finally:
        conn.close()


def verify_admin(username: str, password: str) -> bool:
    """Validate admin login credentials."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT password_hash FROM admins WHERE username = ?",
            (username.strip(),),
        ).fetchone()
        if not row:
            return False
        return row["password_hash"] == hash_password(password)
    finally:
        conn.close()


def add_document_with_chunks(
    title: str,
    category: str,
    filename: str,
    page_count: int,
    chunks_data: List[Dict[str, Any]],
) -> int:
    """Insert document metadata and all its embedded chunks in one transaction."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        uploaded_at = datetime.now().strftime("%Y-%m-%d %H:%M")

        cursor.execute(
            """
            INSERT INTO documents (title, category, filename, page_count, chunk_count, uploaded_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (title, category, filename, page_count, len(chunks_data), uploaded_at),
        )
        document_id = cursor.lastrowid

        cursor.executemany(
            """
            INSERT INTO chunks (document_id, page_number, content, embedding)
            VALUES (?, ?, ?, ?)
            """,
            [
                (
                    document_id,
                    chunk["page_number"],
                    chunk["content"],
                    chunk["embedding_bytes"],
                )
                for chunk in chunks_data
            ],
        )

        conn.commit()
        return document_id
    finally:
        conn.close()


def get_all_documents() -> List[Dict[str, Any]]:
    """Return all uploaded documents sorted by newest first."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, title, category, filename, page_count, chunk_count, uploaded_at
            FROM documents
            ORDER BY id DESC
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_document_by_id(doc_id: int) -> Optional[Dict[str, Any]]:
    """Fetch a single document record by ID."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ?",
            (doc_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_document(doc_id: int) -> bool:
    """Delete a document and automatically cascade-delete its chunks."""
    conn = get_connection()
    try:
        cursor = conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def get_all_chunk_embeddings() -> List[Dict[str, Any]]:
    """Return all chunk IDs and embedding bytes for rebuilding the FAISS index."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id, embedding FROM chunks ORDER BY id ASC"
        ).fetchall()
        return [{"id": row["id"], "embedding": row["embedding"]} for row in rows]
    finally:
        conn.close()


def get_chunks_with_doc_info(chunk_ids: List[int]) -> Dict[int, Dict[str, Any]]:
    """Fetch chunk text and parent document metadata for a list of chunk IDs."""
    if not chunk_ids:
        return {}

    conn = get_connection()
    try:
        placeholders = ",".join("?" for _ in chunk_ids)
        rows = conn.execute(
            f"""
            SELECT
                c.id,
                c.page_number,
                c.content,
                d.title AS document_title,
                d.category AS category
            FROM chunks c
            JOIN documents d ON c.document_id = d.id
            WHERE c.id IN ({placeholders})
            """,
            chunk_ids,
        ).fetchall()
        return {row["id"]: dict(row) for row in rows}
    finally:
        conn.close()


def get_stats() -> Dict[str, int]:
    """Return dashboard counts for documents and chunks."""
    conn = get_connection()
    try:
        doc_count = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        chunk_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        cat_count = conn.execute(
            "SELECT COUNT(DISTINCT category) FROM documents"
        ).fetchone()[0]
        return {
            "total_documents": doc_count,
            "total_chunks": chunk_count,
            "total_categories": cat_count,
        }
    finally:
        conn.close()
