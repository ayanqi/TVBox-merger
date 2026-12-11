import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from merge import merge_configs, strip_json_comments

class Tests(unittest.TestCase):
    def test_address_dedup(self):
        result, stats = merge_configs([
            {'sites': [{'name': 'A', 'api': 'https://EXAMPLE.com/api/'}]},
            {'sites': [{'name': 'B', 'api': 'https://example.com/api'}]}
        ])
        self.assertEqual(result['sites'][0]['name'], 'A')
        self.assertEqual(stats['sites'], 1)
    def test_query_difference(self):
        result, _ = merge_configs([{'parses': [{'url': 'https://a.test/?x=1'}, {'url': 'https://a.test/?x=2'}]}])
        self.assertEqual(len(result['parses']), 2)
    def test_comment(self):
        self.assertEqual(strip_json_comments('{"a":"https://a.test"}// hello'), '{"a":"https://a.test"}')
    def test_global_preference(self):
        result, _ = merge_configs([{'spider': 'first'}, {'spider': 'second'}])
        self.assertEqual(result['spider'], 'first')
if __name__ == '__main__': unittest.main()
