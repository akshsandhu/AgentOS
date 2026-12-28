import os
import json
import hashlib

from pathlib import Path
from uuid import uuid4
from functools import lru_cache

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer


MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


@lru_cache(maxsize=1)
def get_embedding_model():

    return SentenceTransformer(
        MODEL_NAME,
        local_files_only=True
    )


def chunk_document(text, chunk_size=800, overlap=200):

    chunks = []
    step = chunk_size - overlap

    for start in range(0, len(text), step):

        chunk = text[start:start + chunk_size].strip()

        if chunk:
            chunks.append({
                "offset": start,
                "excerpt": chunk
            })

        if start + chunk_size >= len(text):
            break

    return chunks[:100]


def get_cache_directory():

    data_directory = Path(
        os.getenv("AGENTOS_DATA_DIR", "data")
    )

    cache_directory = data_directory / "vector_cache"

    cache_directory.mkdir(
        parents=True,
        exist_ok=True
    )

    return cache_directory


def generate_cache_key(chunks):

    payload = json.dumps(
        {
            "model": MODEL_NAME,
            "cache_version": 1,
            "chunks": chunks
        },
        ensure_ascii=False,
        sort_keys=True
    )

    return hashlib.sha256(
        payload.encode("utf-8")
    ).hexdigest()


def get_or_create_index(chunks, model):

    cache_directory = get_cache_directory()

    cache_key = generate_cache_key(chunks)

    index_path = cache_directory / f"{cache_key}.faiss"

    get_dimension = getattr(
    model,
    "get_embedding_dimension",
    None
)

    if callable(get_dimension):

         dimension = int(get_dimension())

    else:

        dimension = int(
        model.get_sentence_embedding_dimension()
    )


    if index_path.exists():

        try:

            index = faiss.read_index(str(index_path))

            if (
                index.ntotal == len(chunks)
                and index.d == dimension
            ):

                print(f"[RAG] Cache HIT: {cache_key[:12]}")

                return index

        except (RuntimeError, OSError):

            print("[RAG] Invalid cached index. Rebuilding.")

    print(f"[RAG] Cache MISS: {cache_key[:12]}")

    embeddings = model.encode(
        [chunk["excerpt"] for chunk in chunks],
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False
    )

    embeddings = np.ascontiguousarray(
        embeddings,
        dtype="float32"
    )

    index = faiss.IndexFlatIP(dimension)

    index.add(embeddings)

    temp_path = cache_directory / (
        f"{cache_key}.{uuid4().hex}.tmp"
    )

    try:

        faiss.write_index(index, str(temp_path))

        os.replace(temp_path, index_path)

    finally:

        temp_path.unlink(missing_ok=True)

    print(f"[RAG] Vector index saved: {cache_key[:12]}")

    return index


def retrieve_semantic(question, documents, limit=5):

    prepared_documents = []

    for metadata, text in documents:

        if metadata["name"].lower().endswith(".csv"):
            continue

        chunks = chunk_document(text)

        if chunks:
            prepared_documents.append(
                (metadata, chunks)
            )

    if not prepared_documents or limit < 1:
        return []

    model = get_embedding_model()

    query_vector = model.encode(
        [question],
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False
    )

    query_vector = np.ascontiguousarray(
        query_vector,
        dtype="float32"
    )

    results = []

    for metadata, chunks in prepared_documents:

        index = get_or_create_index(
            chunks,
            model
        )

        scores, indices = index.search(
            query_vector,
            min(limit, len(chunks))
        )

        for score, position in zip(
            scores[0],
            indices[0]
        ):

            if position < 0 or score < 0.20:
                continue

            results.append({
                "source": metadata["name"],
                "offset": chunks[position]["offset"],
                "excerpt": chunks[position]["excerpt"],
                "score": round(float(score), 4)
            })

    results.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    return results[:limit]