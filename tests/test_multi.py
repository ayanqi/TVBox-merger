import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from multi_filter import filter_multi
class MultiTests(unittest.TestCase):
 def test_document(self):
  report={'skipped_documents':[],'removed_entries':[]}
  self.assertIsNone(filter_multi({'urls':[{'name':'甲','url':'https://a.test'},{'name':'乙','url':'https://b.test'}]},'x',report))
  self.assertEqual(len(report['skipped_documents']),1)
 def test_embedded(self):
  report={'skipped_documents':[],'removed_entries':[]}
  result=filter_multi({'sites':[{'name':'多仓入口','api':'csp_MultiRepo','key':'multi_repo'},{'name':'多仓影视','api':'https://ok.test/api'}]},'x',report)
  self.assertEqual(len(result['sites']),1)
  self.assertEqual(len(report['removed_entries']),1)
 def test_normal(self):
  report={'skipped_documents':[],'removed_entries':[]}
  result=filter_multi({'sites':[{'name':'正常站点','api':'csp_X'}],'urls':[{'url':'https://a.test'},{'url':'https://b.test'}]},'x',report)
  self.assertEqual(len(result['sites']),1)
if __name__=='__main__':unittest.main()
