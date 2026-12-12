"""
Semantic similarity with Sentence Transformers.

OPTIONAL. The rest of the application works without this module's heavy
dependencies: the model libraries are imported only when a model is needed,
and any failure becomes a SemanticUnavailable error that the caller handles.

HOW IT WORKS
    1. An embedding is a list of numbers (384 for the default model) that a
       language model produces for a piece of text. Texts with similar
       meaning get similar lists.
    2. Cosine similarity compares two lists by the angle between them. The
       vectors are normalized to length 1, so it is just a dot product.
    3. The model reads only about 256 word pieces at a time, so both texts are
       split into passages of roughly 60 words first.
    4. For every passage of the job description we take the most similar
       resume passage, then average those best matches: "how well is each
       part of the job covered by some part of the resume?"

The score has its own scale. It is not a percentage of anything and should
not be compared directly with TF-IDF text similarity.
"""
import importlib.util
import threading

import numpy as np

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
CHUNK_WORDS = 60
MAX_CHUNKS = 60
MAX_PAIR_CHARS = 220

_model = None
_model_name = None
_lock = threading.Lock()


class SemanticUnavailable(Exception):
    """Raised with a short, user-safe reason when semantic matching cannot run."""


def is_installed():
    return importlib.util.find_spec("sentence_transformers") is not None


def load_model(model_name=DEFAULT_MODEL):
    """Load the model once and reuse it (loading takes a few seconds)."""
    global _model, _model_name
    with _lock:
        if _model is not None and _model_name == model_name:
            return _model
        try:
            from sentence_transformers import SentenceTransformer
        except (ImportError, OSError):
            raise SemanticUnavailable(
                "The sentence-transformers package is not installed or could not be loaded."
            )
        try:
            _model = SentenceTransformer(model_name, device="cpu")
        except Exception:
            raise SemanticUnavailable(
                "The language model could not be loaded. The first run needs an internet "
                "connection to download it once."
            )
        _model_name = model_name
        return _model


def split_into_chunks(text, max_words=CHUNK_WORDS):
    """Group lines into passages of at most max_words words."""
    chunks, current = [], []
    for line in text.splitlines():
        words = line.split()
        if not words:
            continue
        if current and len(current) + len(words) > max_words:
            chunks.append(" ".join(current))
            current = []
        current.extend(words)
        while len(current) > max_words:  # one very long line
            chunks.append(" ".join(current[:max_words]))
            current = current[max_words:]
    if current:
        chunks.append(" ".join(current))
    return chunks[:MAX_CHUNKS]


def _percent(value):
    """Convert a cosine value to 0-100. Negative values (opposite meaning) become 0."""
    return round(max(0.0, min(100.0, float(value) * 100)), 1)


def score_from_vectors(job_vectors, resume_vectors, job_chunks, resume_chunks, model_name=DEFAULT_MODEL):
    """The maths, separate from the model so it can be tested with plain numbers."""
    similarity = np.asarray(job_vectors) @ np.asarray(resume_vectors).T  # cosine similarity
    best_per_job_chunk = similarity.max(axis=1)
    best_resume_index = similarity.argmax(axis=1)

    pairs = [
        {
            "job": job_chunks[i][:MAX_PAIR_CHARS],
            "resume": resume_chunks[int(best_resume_index[i])][:MAX_PAIR_CHARS],
            "similarity": _percent(best_per_job_chunk[i]),
        }
        for i in range(len(job_chunks))
    ]
    pairs.sort(key=lambda pair: -pair["similarity"])
    return {
        "similarity": _percent(best_per_job_chunk.mean()),
        "model": model_name,
        "job_chunks": len(job_chunks),
        "resume_chunks": len(resume_chunks),
        "top_pairs": pairs[:3],
    }


def compute_semantic_similarity(job_text, resume_text, model_name=DEFAULT_MODEL):
    """Return the semantic score and its evidence, or raise SemanticUnavailable."""
    job_chunks = split_into_chunks(job_text)
    resume_chunks = split_into_chunks(resume_text)
    if not job_chunks or not resume_chunks:
        raise SemanticUnavailable("There was not enough text to compare.")

    model = load_model(model_name)
    try:
        job_vectors = model.encode(job_chunks, normalize_embeddings=True, show_progress_bar=False)
        resume_vectors = model.encode(resume_chunks, normalize_embeddings=True, show_progress_bar=False)
    except Exception:
        raise SemanticUnavailable("The language model failed while reading the text.")
    return score_from_vectors(job_vectors, resume_vectors, job_chunks, resume_chunks, model_name)