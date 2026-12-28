from io import BytesIO
from pypdf import PdfReader


def extract_pdf_text(raw_bytes):

    reader = PdfReader(BytesIO(raw_bytes))

    if reader.is_encrypted:
        raise ValueError("Password-protected PDFs are not supported.")

    if len(reader.pages) > 100:
        raise ValueError("PDF must contain at most 100 pages.")

    pages = []

    for page_number, page in enumerate(reader.pages, start=1):

        text = page.extract_text() or ""

        if text.strip():
            pages.append(
                f"[Page {page_number}]\n{text}"
            )

    if not pages:
        raise ValueError("No extractable text found in the PDF.")

    result = "\n\n".join(pages)

    if len(result) > 200000:
        raise ValueError("Extracted PDF text exceeds the current limit.")

    return result