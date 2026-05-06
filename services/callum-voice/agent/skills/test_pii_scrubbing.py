import unittest
import sys
import os

# Add parent directory to sys.path to resolve relative imports in skill_registry
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from skills.skill_registry import SkillRegistry
from base_skill import SkillState

class TestPIIScrubbing(unittest.TestCase):
    def setUp(self):
        self.registry = SkillRegistry()

    def test_recursive_scrubbing(self):
        params = {
            "email": "test@example.com",
            "metadata": {
                "phone": "123-456-7890",
                "list_of_pii": ["test2@example.com", "987.654.3210", "clean string"]
            },
            "clean_key": "safe"
        }
        
        scrubbed = self.registry._scrub_params(params)
        
        self.assertEqual(scrubbed["email"], "[EMAIL]")
        self.assertEqual(scrubbed["metadata"]["phone"], "[PHONE]")
        self.assertEqual(scrubbed["metadata"]["list_of_pii"][0], "[EMAIL]")
        self.assertEqual(scrubbed["metadata"]["list_of_pii"][1], "[PHONE]")
        self.assertEqual(scrubbed["metadata"]["list_of_pii"][2], "clean string")
        self.assertEqual(scrubbed["clean_key"], "safe")

    def test_deeply_nested(self):
        params = {"a": {"b": [{"c": "nested@email.com"}]}}
        scrubbed = self.registry._scrub_params(params)
        self.assertEqual(scrubbed["a"]["b"][0]["c"], "[EMAIL]")

if __name__ == "__main__":
    unittest.main()
