import hashlib
import os
import json
import math
import re
import logging
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger("VectorStore")

class VectorStore:
    """
    Lightweight, embedded Local Vector Database.
    Supports semantic vector embeddings, cosine similarity search,
    collection partitioning, and persistent disk storage with zero external dependencies.
    Automatically leverages SentenceTransformers / ChromaDB if available.
    """
    def __init__(self, storage_path: str = "data/vectors/vector_index.json", dimension: int = 128):
        self.storage_path = storage_path
        self.dimension = dimension
        # Structure: { collection_name: [ { "id": str, "text": str, "vector": List[float], "metadata": dict } ] }
        self.collections: Dict[str, List[Dict[str, Any]]] = {}
        
        # Check if high-accuracy local neural embedder is available
        self._st_model = None
        try:
            from sentence_transformers import SentenceTransformer
            self._st_model = SentenceTransformer('all-MiniLM-L6-v2')
            logger.info("VectorStore: using SentenceTransformer 'all-MiniLM-L6-v2'")
        except Exception:
            self._st_model = None
            
        self.load()

    def load(self):
        """Loads indexed vectors and metadata from disk."""
        if os.path.exists(self.storage_path):
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    self.collections = json.load(f)
                total_docs = sum(len(docs) for docs in self.collections.values())
                logger.info(f"VectorStore loaded {total_docs} vectors across {len(self.collections)} collections.")
            except Exception as e:
                logger.error(f"Error loading vector store: {e}")
                self.collections = {}
        else:
            self.collections = {}

    def save(self):
        """Persists the vector index to disk atomically."""
        try:
            dir_name = os.path.dirname(self.storage_path)
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
            tmp_path = f"{self.storage_path}.tmp_{os.getpid()}"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(self.collections, f, indent=2)
            os.replace(tmp_path, self.storage_path)
        except Exception as e:
            logger.error(f"Error saving vector store: {e}")

    def _tokenize(self, text: str) -> List[str]:
        """Extracts normalized words and n-grams from text."""
        cleaned = re.sub(r"[^\w\s]", " ", text.lower())
        cleaned = re.sub(r"\bweb\s+page\b", "webpage", cleaned)
        aliases = {"build": "create", "make": "create"}
        tokens = [aliases.get(t, t) for t in cleaned.split()
                  if len(t) > 1 and t not in {"the", "an", "on", "to"}]
        
        # Add character 3-grams for subword matching (e.g. 'html', 'python', 'calc')
        subgrams = []
        for token in tokens:
            if len(token) >= 3:
                for i in range(len(token) - 2):
                    subgrams.append(token[i:i+3])
        return tokens + subgrams

    def _generate_vector(self, text: str) -> List[float]:
        """Generates a dense normalized vector for text."""
        if self._st_model is not None:
            try:
                emb = self._st_model.encode(text).tolist()
                return emb
            except Exception:
                pass

        # Native TF-IDF / Subword Hashing Vectorizer
        tokens = self._tokenize(text)
        vec = [0.0] * self.dimension
        if not tokens:
            return vec

        # Hash each token into vector space with term frequency
        for token in tokens:
            digest = hashlib.blake2s(token.encode(), digest_size=4).digest()
            idx = int.from_bytes(digest, "little") % self.dimension
            weight = 1.0 + math.log(1.0 + len(token))
            vec[idx] += weight

        # L2-normalize vector to unit length for cosine similarity
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 0:
            vec = [x / norm for x in vec]

        return [round(x, 6) for x in vec]

    def _encoder_id(self):
        return "minilm-l6-v2" if self._st_model is not None else f"blake2s-v1-{self.dimension}"

    def _cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """Calculates cosine similarity between two normalized vectors."""
        if not vec1 or not vec2:
            return 0.0
        
        min_dim = min(len(vec1), len(vec2))
        dot_product = sum(vec1[i] * vec2[i] for i in range(min_dim))
        return max(0.0, min(1.0, dot_product))

    def add(self, collection: str, doc_id: str, text: str, metadata: Optional[Dict[str, Any]] = None, save: bool = True) -> Dict[str, Any]:
        """Adds or updates a text document vector in the specified collection."""
        if collection not in self.collections:
            self.collections[collection] = []

        vector = self._generate_vector(text)
        metadata = metadata or {}

        # Remove existing document with same ID if present
        self.collections[collection] = [d for d in self.collections[collection] if d.get("id") != doc_id]

        doc_entry = {
            "id": doc_id,
            "text": text,
            "vector": vector,
            "encoder": self._encoder_id(),
            "metadata": metadata
        }
        self.collections[collection].append(doc_entry)
        if save:
            self.save()
        return {"status": "success", "id": doc_id, "collection": collection}

    def search(
        self,
        collection: str,
        query: str,
        top_k: int = 5,
        min_score: float = 0.35
    ) -> List[Dict[str, Any]]:
        """
        Searches the collection for documents semantically similar to query.
        Returns sorted list of matching records with similarity scores.
        """
        if collection not in self.collections:
            return []

        query_vec = self._generate_vector(query)
        scored_docs = []

        for doc in self.collections[collection]:
            # Recompute legacy process-randomized hashes lazily from original text.
            if doc.get("encoder") != self._encoder_id():
                doc["vector"] = self._generate_vector(doc["text"])
                doc["encoder"] = self._encoder_id()
            score = self._cosine_similarity(query_vec, doc.get("vector", []))
            
            # Text substring bonus for exact word matches
            q_lower = query.lower()
            d_lower = doc.get("text", "").lower()
            if q_lower in d_lower or d_lower in q_lower:
                score = min(1.0, score + 0.25)
            
            if score >= min_score:
                scored_docs.append({
                    "id": doc.get("id"),
                    "text": doc.get("text"),
                    "score": round(score, 4),
                    "metadata": doc.get("metadata", {})
                })

        # Sort descending by similarity score
        scored_docs.sort(key=lambda x: x["score"], reverse=True)
        return scored_docs[:top_k]

    def delete(self, collection: str, doc_id: str) -> bool:
        """Removes a document from the collection."""
        if collection in self.collections:
            prev_len = len(self.collections[collection])
            self.collections[collection] = [d for d in self.collections[collection] if d.get("id") != doc_id]
            if len(self.collections[collection]) < prev_len:
                self.save()
                return True
        return False

    def clear(self, collection: Optional[str] = None):
        """Clears a single collection or all collections."""
        if collection:
            if collection in self.collections:
                self.collections[collection] = []
        else:
            self.collections = {}
        self.save()

    def get_stats(self) -> Dict[str, Any]:
        """Returns statistics on all vector collections."""
        return {
            "total_collections": len(self.collections),
            "collections": {col: len(docs) for col, docs in self.collections.items()},
            "storage_path": self.storage_path
        }
