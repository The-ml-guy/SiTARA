import os
import json
import time
import logging
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger("FaceMemory")

class FaceMemory:
    def __init__(self, registry_path: str = "data/faces/face_registry.json"):
        self.registry_path = registry_path
        self.users: Dict[str, Dict[str, Any]] = {}
        self.load()

    def load(self):
        """Loads user face profiles and embeddings from disk."""
        if os.path.exists(self.registry_path):
            try:
                with open(self.registry_path, "r", encoding="utf-8") as f:
                    self.users = json.load(f)
                logger.info(f"Loaded {len(self.users)} user face profile(s) from {self.registry_path}")
            except Exception as e:
                logger.error(f"Error loading face registry: {e}")
                self.users = {}
        else:
            self.users = {}

    def save(self):
        """Persists the face profile registry to disk."""
        try:
            dir_name = os.path.dirname(self.registry_path)
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
            with open(self.registry_path, "w", encoding="utf-8") as f:
                json.dump(self.users, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving face registry to {self.registry_path}: {e}")

    def register_user(self, name: str, image_path: str, embedding: List[float], metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Registers a new user or adds a new face sample to an existing profile.
        """
        name_key = name.strip()
        if not name_key:
            return {"status": "error", "message": "User name cannot be empty"}

        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        if name_key in self.users:
            profile = self.users[name_key]
            # Avoid duplicate image paths
            if image_path not in profile.get("images", []):
                profile["images"].append(image_path)
            # Store embedding sample
            if "embeddings" not in profile:
                profile["embeddings"] = []
            profile["embeddings"].append(embedding)
            profile["last_updated"] = now_iso
            if metadata:
                profile["metadata"].update(metadata)
            self.save()
            return {
                "status": "success",
                "message": f"Added new face sample for '{name_key}' (total samples: {len(profile['embeddings'])})",
                "user": name_key,
                "samples": len(profile["embeddings"])
            }

        # New user profile
        self.users[name_key] = {
            "name": name_key,
            "created_at": now_iso,
            "last_updated": now_iso,
            "images": [image_path],
            "embeddings": [embedding],
            "metadata": metadata or {}
        }
        self.save()
        logger.info(f"Successfully registered new user face profile: '{name_key}'")
        return {
            "status": "success",
            "message": f"Successfully enrolled new user '{name_key}'",
            "user": name_key,
            "samples": 1
        }

    def get_user(self, name: str) -> Optional[Dict[str, Any]]:
        """Retrieves a single user's face profile."""
        return self.users.get(name.strip())

    def get_all_users(self) -> Dict[str, Any]:
        """Returns a summarized list of all registered users."""
        summary = {}
        for name, data in self.users.items():
            summary[name] = {
                "name": data.get("name", name),
                "created_at": data.get("created_at"),
                "samples_count": len(data.get("embeddings", [])),
                "image_paths": data.get("images", []),
                "metadata": data.get("metadata", {})
            }
        return summary

    def delete_user(self, name: str) -> bool:
        """Removes a user and their embeddings from the registry."""
        name_key = name.strip()
        if name_key in self.users:
            del self.users[name_key]
            self.save()
            logger.info(f"Deleted user profile: '{name_key}'")
            return True
        return False

    def find_match(self, query_embedding: List[float], similarity_func, threshold: float = 0.363) -> Tuple[Optional[str], float, Optional[Dict[str, Any]]]:
        """
        Finds the closest registered user matching the query face embedding.
        
        :param query_embedding: 128-d face feature vector.
        :param similarity_func: Function (emb1, emb2) -> float (e.g. Cosine similarity score).
        :param threshold: Minimum similarity threshold for a match.
        :return: Tuple of (matched_user_name, highest_score, user_profile)
        """
        best_user = None
        best_score = -1.0
        best_profile = None

        for name, profile in self.users.items():
            embeddings = profile.get("embeddings", [])
            for emb in embeddings:
                score = similarity_func(query_embedding, emb)
                if score > best_score:
                    best_score = score
                    best_user = name
                    best_profile = profile

        if best_score >= threshold and best_user is not None:
            return best_user, float(best_score), best_profile
        
        return None, float(best_score) if best_score > -1.0 else 0.0, None
