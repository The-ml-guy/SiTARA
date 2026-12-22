import os
import shutil
import unittest
from sitara.memory.vector_store import VectorStore
from sitara.memory.long_term_memory import LongTermMemory

class TestVectorMemory(unittest.TestCase):
    def setUp(self):
        self.test_dir = "tests/temp_vector_test"
        os.makedirs(self.test_dir, exist_ok=True)
        self.test_store_path = os.path.join(self.test_dir, "test_vectors.json")
        self.test_ltm_path = os.path.join(self.test_dir, "test_ltm.json")
        self.vector_store = VectorStore(storage_path=self.test_store_path)
        self.ltm = LongTermMemory(filepath=self.test_ltm_path, vector_store=self.vector_store)

    def tearDown(self):
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_vector_generation_and_cosine_similarity(self):
        v1 = self.vector_store._generate_vector("create python web scraper")
        v2 = self.vector_store._generate_vector("build python web scraping tool")
        v3 = self.vector_store._generate_vector("play hindi music on youtube")

        sim_related = self.vector_store._cosine_similarity(v1, v2)
        sim_unrelated = self.vector_store._cosine_similarity(v1, v3)

        self.assertGreater(sim_related, sim_unrelated)
        self.assertGreater(sim_related, 0.4)

    def test_vector_store_persistence_and_search(self):
        self.vector_store.add("docs", "doc1", "FastAPI web server with uvicorn", {"type": "backend"})
        self.vector_store.add("docs", "doc2", "Flutter desktop and web user interface", {"type": "frontend"})

        # Verify disk persistence
        self.assertTrue(os.path.exists(self.test_store_path))

        # Search
        results = self.vector_store.search("docs", "create a fastapi backend server", top_k=1)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "doc1")
        self.assertEqual(results[0]["metadata"]["type"], "backend")

    def test_semantic_skill_retrieval(self):
        # Add a skill
        workflow = [
            {"id": "t1", "agent": "developer", "description": "Create hello.html on Desktop", "dependencies": []},
            {"id": "t2", "agent": "tester", "description": "Verify hello.html exists", "dependencies": ["t1"]}
        ]
        self.ltm.add_skill("Create a simple html webpage on the desktop", workflow)

        # Retrieve with paraphrased query
        matched = self.ltm.get_matching_skill("build an html web page on desktop")
        self.assertIsNotNone(matched)
        self.assertEqual(len(matched), 2)
        self.assertEqual(matched[0]["agent"], "developer")

    def test_failure_log_semantic_search(self):
        self.ltm.add_failure_log(
            goal="install python package with pip",
            error_msg="No module named requests",
            solution_applied="Run 'pip install requests' in powershell"
        )
        
        matches = self.ltm.search_failures("module missing error requests")
        self.assertGreater(len(matches), 0)
        self.assertIn("pip install requests", matches[0]["metadata"]["solution"])

if __name__ == "__main__":
    unittest.main()
