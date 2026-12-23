import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import faiss
import fitz  # PyMuPDF
import numpy as np
from dotenv import load_dotenv
from google import genai
from google.genai import types
from sentence_transformers import SentenceTransformer

from backend import database

load_dotenv()

INDEX_PATH = database.STORAGE_DIR / "campusgpt.index"
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"


class RAGPipeline:
    """Handles PDF extraction (digital + Gemini OCR), chunking, embeddings, and FAISS search."""

    def __init__(self) -> None:
        self.model: Optional[SentenceTransformer] = None
        self.index: Optional[faiss.IndexFlatIP] = None
        self.chunk_ids: List[int] = []

    def initialize(self) -> None:
        """Load embedding model once and sync the FAISS index from SQLite."""
        print(f"[CampusGPT] Loading SentenceTransformer model ({EMBEDDING_MODEL_NAME})...")
        self.model = SentenceTransformer(EMBEDDING_MODEL_NAME)
        self.rebuild_index()
        print(f"[CampusGPT] RAG pipeline ready. Indexed chunks: {len(self.chunk_ids)}")

    def _ensure_model(self) -> SentenceTransformer:
        if self.model is None:
            self.model = SentenceTransformer(EMBEDDING_MODEL_NAME)
        return self.model

    @staticmethod
    def _ocr_page_with_gemini(page: fitz.Page) -> str:
        """Fallback OCR for scanned/image-based PDF pages using Gemini Vision."""
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key or api_key == "your_gemini_api_key_here":
            raise ValueError(
                "This PDF appears to be a scanned image. Add a valid GEMINI_API_KEY in .env to enable automatic OCR."
            )

        model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

        # Render the PDF page to a PNG image in memory
        pix = page.get_pixmap(dpi=150)
        img_bytes = pix.tobytes("png")

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents=[
                "Extract and transcribe all readable text from this college document image accurately. "
                "Return only the extracted text without any extra commentary.",
                types.Part.from_bytes(data=img_bytes, mime_type="image/png"),
            ],
        )
        return (response.text or "").strip()

    @classmethod
    def extract_text_from_pdf(cls, pdf_path: Path) -> Tuple[List[Dict[str, Any]], int]:
        """Extract text page-by-page using PyMuPDF, with Gemini OCR fallback for scanned pages."""
        pages_text: List[Dict[str, Any]] = []

        # Context manager closes the file immediately (prevents Windows file-lock errors)
        with fitz.open(pdf_path) as doc:
            total_pages = len(doc)
            for page_index, page in enumerate(doc, start=1):
                raw_text = page.get_text("text") or ""
                cleaned_text = re.sub(r"\s+", " ", raw_text).strip()

                # If page has little/no selectable text, treat it as scanned and run Gemini OCR
                if len(cleaned_text) < 20:
                    print(f"[CampusGPT] Page {page_index}/{total_pages} looks scanned. Running Gemini OCR...")
                    ocr_text = cls._ocr_page_with_gemini(page)
                    cleaned_text = re.sub(r"\s+", " ", ocr_text).strip()

                if cleaned_text:
                    pages_text.append(
                        {
                            "page_number": page_index,
                            "text": cleaned_text,
                        }
                    )

        return pages_text, total_pages

    @staticmethod
    def split_into_chunks(
        pages_text: List[Dict[str, Any]],
        chunk_size: int = 160,
        overlap: int = 35,
    ) -> List[Dict[str, Any]]:
        """Split each page's text into overlapping word chunks while keeping page numbers."""
        chunks: List[Dict[str, Any]] = []

        for page in pages_text:
            words = page["text"].split()
            page_num = page["page_number"]

            if len(words) <= chunk_size:
                chunks.append({"page_number": page_num, "content": page["text"]})
                continue

            step = max(1, chunk_size - overlap)
            for start in range(0, len(words), step):
                chunk_words = words[start : start + chunk_size]
                if not chunk_words:
                    break
                chunks.append(
                    {
                        "page_number": page_num,
                        "content": " ".join(chunk_words),
                    }
                )
                if start + chunk_size >= len(words):
                    break

        return chunks

    def embed_texts(self, texts: List[str]) -> np.ndarray:
        """Generate L2-normalized float32 embeddings so inner product equals cosine similarity."""
        model = self._ensure_model()
        vectors = model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.ascontiguousarray(vectors, dtype=np.float32)

    def rebuild_index(self) -> None:
        """Rebuild the FAISS index from all active chunks stored in SQLite."""
        rows = database.get_all_chunk_embeddings()
        self.chunk_ids = []

        if not rows:
            self.index = None
            if INDEX_PATH.exists():
                INDEX_PATH.unlink()
            return

        vectors = []
        for row in rows:
            vec = np.frombuffer(row["embedding"], dtype=np.float32)
            vectors.append(vec)
            self.chunk_ids.append(row["id"])

        matrix = np.ascontiguousarray(np.vstack(vectors), dtype=np.float32)
        dimension = matrix.shape[1]

        index = faiss.IndexFlatIP(dimension)
        index.add(matrix)

        self.index = index
        database.ensure_storage_dirs()
        faiss.write_index(index, str(INDEX_PATH))

    def process_and_index_pdf(
        self,
        pdf_path: Path,
        title: str,
        category: str,
        stored_filename: str,
    ) -> Dict[str, Any]:
        """Full ingestion pipeline: PDF -> Text/OCR -> Chunks -> Embeddings -> SQLite & FAISS."""
        pages_text, total_pages = self.extract_text_from_pdf(pdf_path)
        if not pages_text:
            raise ValueError(
                "No readable text was found in this PDF, even after OCR."
            )

        chunks = self.split_into_chunks(pages_text)
        chunk_texts = [c["content"] for c in chunks]
        embeddings = self.embed_texts(chunk_texts)

        chunks_to_store = []
        for chunk, vec in zip(chunks, embeddings):
            chunks_to_store.append(
                {
                    "page_number": chunk["page_number"],
                    "content": chunk["content"],
                    "embedding_bytes": vec.astype(np.float32).tobytes(),
                }
            )

        doc_id = database.add_document_with_chunks(
            title=title,
            category=category,
            filename=stored_filename,
            page_count=total_pages,
            chunks_data=chunks_to_store,
        )

        self.rebuild_index()

        return {
            "id": doc_id,
            "title": title,
            "category": category,
            "page_count": total_pages,
            "chunk_count": len(chunks_to_store),
        }

    def search(
        self,
        query: str,
        top_k: int = 4,
        category: Optional[str] = None,
        min_score: float = 0.25,
    ) -> List[Dict[str, Any]]:
        """Retrieve top relevant chunks for a student query using FAISS."""
        if self.index is None or self.index.ntotal == 0:
            return []

        query_vec = self.embed_texts([query])

        # Fetch extra candidates when filtering by a specific category
        search_k = min(top_k * 5 if category else top_k, self.index.ntotal)
        scores, indices = self.index.search(query_vec, search_k)

        candidate_pairs = []
        for score, idx in zip(scores[0], indices[0]):
            if idx == -1 or idx >= len(self.chunk_ids):
                continue
            if float(score) < min_score:
                continue
            candidate_pairs.append((self.chunk_ids[idx], float(score)))

        if not candidate_pairs:
            return []

        chunk_ids = [cid for cid, _ in candidate_pairs]
        chunk_map = database.get_chunks_with_doc_info(chunk_ids)

        results: List[Dict[str, Any]] = []
        for cid, score in candidate_pairs:
            info = chunk_map.get(cid)
            if not info:
                continue
            if category and info["category"].lower() != category.lower():
                continue

            results.append(
                {
                    "chunk_id": cid,
                    "content": info["content"],
                    "page_number": info["page_number"],
                    "document_title": info["document_title"],
                    "category": info["category"],
                    "score": round(score, 4),
                }
            )
            if len(results) >= top_k:
                break

        return results


# Single shared pipeline instance used by FastAPI
rag_pipeline = RAGPipeline()