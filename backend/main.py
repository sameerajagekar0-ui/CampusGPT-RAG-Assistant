import re
import secrets
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional, Set

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend import database
from backend.gemini_service import generate_grounded_answer
from backend.rag import rag_pipeline

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

ALLOWED_CATEGORIES = {"Notices", "Syllabus", "Regulations", "Other"}
ACTIVE_ADMIN_TOKENS: Set[str] = set()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize SQLite database and FAISS RAG index on server startup."""
    database.init_db()
    rag_pipeline.initialize()
    yield


app = FastAPI(
    title="CampusGPT – Smart College Knowledge Assistant",
    version="1.0.0",
    lifespan=lifespan,
)

# Serve frontend CSS and JS files under /static
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


# ---------- Pydantic Request Models ----------

class AdminLoginRequest(BaseModel):
    username: str
    password: str


class StudentQuestionRequest(BaseModel):
    question: str
    category: Optional[str] = None


# ---------- Auth Helper ----------

def verify_admin_token(authorization: Optional[str] = Header(None)) -> str:
    """Check Bearer token sent by the Admin Panel."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Admin authentication required.")

    token = authorization.split(" ", 1)[1].strip()
    if token not in ACTIVE_ADMIN_TOKENS:
        raise HTTPException(status_code=401, detail="Invalid or expired session. Please log in again.")
    return token


# ---------- Frontend Page Routes ----------

@app.get("/")
def serve_student_page():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/admin")
def serve_admin_page():
    return FileResponse(FRONTEND_DIR / "admin.html")


# ---------- Health Check ----------

@app.get("/api/health")
def health_check():
    stats = database.get_stats()
    return {"status": "ok", **stats}


# ---------- Admin Routes ----------

@app.post("/api/admin/login")
def admin_login(payload: AdminLoginRequest):
    if not database.verify_admin(payload.username, payload.password):
        raise HTTPException(status_code=401, detail="Invalid username or password.")

    token = secrets.token_hex(32)
    ACTIVE_ADMIN_TOKENS.add(token)
    return {
        "message": "Login successful.",
        "token": token,
        "username": payload.username.strip(),
    }


@app.post("/api/admin/logout")
def admin_logout(token: str = Depends(verify_admin_token)):
    ACTIVE_ADMIN_TOKENS.discard(token)
    return {"message": "Logged out successfully."}


@app.get("/api/admin/documents")
def list_documents(_: str = Depends(verify_admin_token)):
    return {
        "documents": database.get_all_documents(),
        "stats": database.get_stats(),
    }


@app.post("/api/admin/upload")
async def upload_document(
    title: str = Form(...),
    category: str = Form(...),
    file: UploadFile = File(...),
    _: str = Depends(verify_admin_token),
):
    clean_title = title.strip()
    clean_category = category.strip()

    if not clean_title:
        raise HTTPException(status_code=400, detail="Document title is required.")

    if clean_category not in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Category must be one of: {', '.join(sorted(ALLOWED_CATEGORIES))}.",
        )

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF (.pdf) files are supported.")

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")

    # Save PDF safely in storage/uploads/
    safe_original = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename).name)
    stored_filename = f"{uuid.uuid4().hex[:10]}_{safe_original}"
    saved_path = database.UPLOADS_DIR / stored_filename

    database.ensure_storage_dirs()
    saved_path.write_bytes(file_bytes)

    try:
        doc_info = rag_pipeline.process_and_index_pdf(
            pdf_path=saved_path,
            title=clean_title,
            category=clean_category,
            stored_filename=stored_filename,
        )
    except ValueError as err:
        if saved_path.exists():
            saved_path.unlink()
        raise HTTPException(status_code=400, detail=str(err))
    except Exception as err:
        if saved_path.exists():
            saved_path.unlink()
        raise HTTPException(status_code=500, detail=f"Failed to process PDF: {str(err)}")

    return {
        "message": f"'{clean_title}' uploaded and indexed ({doc_info['chunk_count']} chunks).",
        "document": doc_info,
    }


@app.delete("/api/admin/documents/{doc_id}")
def delete_document(doc_id: int, _: str = Depends(verify_admin_token)):
    doc = database.get_document_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    # Remove from SQLite (cascades to chunks) and rebuild FAISS index
    database.delete_document(doc_id)
    rag_pipeline.rebuild_index()

    # Remove physical PDF file from disk
    pdf_path = database.UPLOADS_DIR / doc["filename"]
    if pdf_path.exists():
        try:
            pdf_path.unlink()
        except OSError:
            pass

    return {"message": f"Document '{doc['title']}' and its indexed vectors were deleted."}


# ---------- Student Chatbot Route ----------

@app.post("/api/student/ask")
def ask_question(payload: StudentQuestionRequest):
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Please enter a valid question.")

    selected_category = None
    if payload.category and payload.category != "All":
        if payload.category in ALLOWED_CATEGORIES:
            selected_category = payload.category

    # Check if any documents exist at all
    stats = database.get_stats()
    if stats["total_chunks"] == 0:
        return {
            "answer": "No college documents have been uploaded yet. Please ask your admin to upload PDFs in the Admin Panel.",
            "sources": [],
        }

    retrieved_chunks = rag_pipeline.search(
        query=question,
        top_k=4,
        category=selected_category,
    )

    try:
        result = generate_grounded_answer(question, retrieved_chunks)
    except ValueError as err:
        raise HTTPException(status_code=500, detail=str(err))
    except Exception as err:
        raise HTTPException(
            status_code=500,
            detail=f"Error communicating with Gemini API: {str(err)}",
        )

    return result
