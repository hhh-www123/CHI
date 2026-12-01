"""Check idempotent anchor patch without modifying any repository file."""
import unittest
from scripts.install_advanced_ranking import patch_source


class InstallerTests(unittest.TestCase):
    def test_insertion_is_idempotent(self):
        sample = ('from .candidate_ranking import evaluate, diversity\n'
                  '            ordered = sorted(results, key=lambda item: (-item["evaluation"]["score"], item["strategy"]))\n')
        once = patch_source(sample)
        twice = patch_source(once)
        self.assertEqual(once, twice)
        self.assertIn('rerank_results(results, accepted, instruction)', once)

    def test_refuses_unknown_file(self):
        with self.assertRaises(RuntimeError):
            patch_source('some other version')


if __name__ == '__main__':
    unittest.main()
