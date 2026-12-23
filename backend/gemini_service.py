import os
from typing import Any, Dict, List

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

UNAVAILABLE_MESSAGE = (
    "I could not find this information in the uploaded college documents. "
    "Please check with the college administration or try rephrasing your question."
)

NOT_FOUND_TOKEN = "NO_RELEVANT_INFO_FOUND"

SYSTEM_INSTRUCTION = f"""You are CampusGPT, a helpful college knowledge assistant.
Follow these rules strictly:
1. Answer the student's question ONLY using the provided college document excerpts.
2. Do NOT use outside knowledge, assumptions, or guesswork.
3. Keep your answer clear, well-structured, and easy for a college student to read.
4. If the provided excerpts do NOT contain the answer to the question, respond ONLY with this exact text:
{NOT_FOUND_TOKEN}
"""


def generate_grounded_answer(
    question: str,
    retrieved_chunks: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Generate an answer strictly from retrieved FAISS chunks using Gemini."""
    if not retrieved_chunks:
        return {
            "answer": UNAVAILABLE_MESSAGE,
            "sources": [],
        }

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        raise ValueError(
            "GEMINI_API_KEY is missing. Please add your Gemini API key to the .env file and restart the server."
        )

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    # Format retrieved chunks clearly for Gemini
    context_blocks = []
    for i, chunk in enumerate(retrieved_chunks, start=1):
        block = (
            f"[Excerpt {i} | Document: {chunk['document_title']} | "
            f"Category: {chunk['category']} | Page: {chunk['page_number']}]\n"
            f"{chunk['content']}"
        )
        context_blocks.append(block)

    context_text = "\n\n".join(context_blocks)
    user_prompt = (
        f"COLLEGE DOCUMENT EXCERPTS:\n{context_text}\n\n"
        f"STUDENT QUESTION:\n{question}\n\n"
        f"Answer strictly based on the excerpts above:"
    )

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
        ),
    )

    answer_text = (response.text or "").strip()

    if not answer_text or NOT_FOUND_TOKEN in answer_text:
        return {
            "answer": UNAVAILABLE_MESSAGE,
            "sources": [],
        }

    # Deduplicate source citations by (document_title, page_number)
    seen = set()
    sources = []
    for chunk in retrieved_chunks:
        key = (chunk["document_title"], chunk["page_number"])
        if key not in seen:
            seen.add(key)
            sources.append(
                {
                    "document_title": chunk["document_title"],
                    "category": chunk["category"],
                    "page_number": chunk["page_number"],
                }
            )

    return {
        "answer": answer_text,
        "sources": sources,
    }
