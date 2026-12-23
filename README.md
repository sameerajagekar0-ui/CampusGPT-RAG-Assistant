# CampusGPT – Smart College Knowledge Assistant using RAG

CampusGPT is a B.Tech CSE mini project that lets college administrators upload official PDFs (Notices, Syllabus, Regulations, Other) and enables students to ask natural-language questions grounded strictly in those documents.

## Tech Stack
- **Frontend:** HTML5, CSS3, Vanilla JavaScript (Blue & White responsive theme)
- **Backend:** Python, FastAPI, Uvicorn
- **RAG Pipeline:** PyMuPDF (`fitz`), Sentence Transformers (`all-MiniLM-L6-v2`), FAISS (`IndexFlatIP`)
- **LLM:** Google Gemini API (`google-genai` SDK)
- **Database:** SQLite3

## RAG Architecture
1. **Indexing Flow:** PDF Upload -> PyMuPDF Page-wise Text Extraction -> Overlapping Word Chunking -> SentenceTransformer Embeddings -> SQLite + FAISS Vector Index.
2. **Query Flow:** Student Question -> Query Embedding -> FAISS Cosine Similarity Search -> Top-K Context Chunks -> Gemini API (Strict Grounding Prompt) -> Answer + Document & Page Citations.

## Default Credentials
- **Admin Panel (`/admin`):** Username `admin` | Password `admin123`
- **Student Panel (`/`):** Enter any Name and Roll Number.

## Setup (Windows 10/11 + VS Code)
1. Extract `CampusGPT.zip` and open the `CampusGPT` folder in VS Code.
2. Open the integrated terminal (`Ctrl + ~`) and create a virtual environment:
   ```cmd
   python -m venv venv
   ```
3. Activate the virtual environment:
   - Command Prompt: `venv\Scripts\activate`
   - PowerShell: `.\venv\Scripts\Activate.ps1`
4. Install dependencies:
   ```cmd
   pip install -r requirements.txt
   ```
5. Create `.env` from `.env.example` and add your Gemini API key:
   ```cmd
   copy .env.example .env
   ```
6. Start the server:
   ```cmd
   python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
   ```
   (Or double-click `start.bat` after step 5.)
7. Open `http://127.0.0.1:8000` (Student) or `http://127.0.0.1:8000/admin` (Admin).
