import unittest,copy,io,zipfile,tempfile
from pathlib import Path
from unittest.mock import patch
from clean_rules import clean,prepare,canonical_jars,audit_jars,final_rules,missing_paths,validate_final, direct_url, normalize_links
class Regression(unittest.TestCase):
    def test_provider(self):
        from dedup_sites import dedup_sites
        d={'sites':[{'key':'a','type':1,'api':'http://example.org/api.php/provide/vod/'},{'key':'b','type':1,'api':'https://beiyong.example.org/api.php/provide/vod'},{'key':'c','type':3,'api':'csp_X','jar':'a'},{'key':'d','type':3,'api':'csp_X','jar':'b'}]}
        self.assertEqual(len(dedup_sites(d,{}, {"provider_aliases":{"example.org":"demo","beiyong.example.org":"demo"}})),1)
        self.assertEqual([s['key'] for s in d['sites']],['b','c','d'])

    def test_direct_urls(self):
        raw='https://raw.githubusercontent.com/u/r/main/index.json?x=1;md5;abc'
        for host in ('gh-proxy.com','ghproxy.net','gh.llkk.cc','ghfast.top','gh-proxy.org','ghproxy.com','mirror.ghproxy.com'):
            self.assertEqual(direct_url('https://'+host+'/'+raw),raw)
        for host in ('fastly.jsdelivr.net','cdn.jsdmirror.com','cdn.jsdelivr.net'):
            self.assertEqual(direct_url('https://'+host+'/gh/u/r@main/index.json?x=1;md5;abc'),raw)
        self.assertEqual(direct_url('https://ghproxy.net/https://github.com/u/r/blob/main/a.jar'),'https://raw.githubusercontent.com/u/r/main/a.jar')
        self.assertEqual(direct_url('http://127.0.0.1:9978/proxy'), 'http://127.0.0.1:9978/proxy')
        self.assertEqual(direct_url('https://ghproxy.net/https://other.example/a'), 'https://ghproxy.net/https://other.example/a')
        x={'ext':{'url':'https://ghproxy.net/'+raw},'proxy':['raw.githubusercontent.com']}; y=normalize_links(x,{})
        self.assertEqual(y['ext']['url'],raw); self.assertEqual(normalize_links(y,{}),y)
    def test_dns_ai(self):
        d={'doh':[{'name':'a','url':'https://a/dns-query'},{'name':'b','url':'https://a/dns-query'},{'name':'proxy','hosts':['a']}], 'rules':[{'hosts':['http'],'rules':[{'regexp':a}]} for a in ('AI','AI2')]}
        x=clean(d,{}); self.assertEqual(len(x['doh']),1); self.assertEqual(len([r for r in x['rules'] if 'rules' in r]),2); self.assertEqual(clean(x,{}),x)
    def test_dependencies(self):
        d=prepare({'spider':'./a.jar','sites':[{'api':'csp_X','ext':{'json':'./a.json'}}]},'https://example.org/sub/config.json',{})
        self.assertEqual(d['sites'][0]['jar'],'https://example.org/sub/a.jar'); self.assertEqual(d['sites'][0]['ext']['json'],'https://example.org/sub/a.json')
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(missing_paths({'api':'./a.py'},Path(root)),['./a.py']); (Path(root)/'a.py').touch(); self.assertFalse(missing_paths({'api':'./a.py'},Path(root)))
    def test_bytes(self):
        a='https://example.org/a.jar'; b='https://example.org/b.jar'; buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:z.writestr('classes.dex',b'test')
        data=buf.getvalue(); d={'spider':a+';md5;old','sites':[{'jar':b},{'jar':a}]}; r={}
        with patch('urllib.request.urlopen',side_effect=lambda *a,**k:io.BytesIO(data)) as m:
            audit_jars(d,r); self.assertEqual(m.call_count,2)
        canonical_jars(d,r); self.assertEqual(d['sites'][0]['jar'],a); self.assertEqual(d['spider'],a)
        self.assertNotIn('sha256',str(r)); self.assertNotIn('md5',str(r))
    def test_regex(self):
        d={'rules':[{'regex':[r'#EXTINF.*?\s+.*?08646.*?\.ts']}]}; x=final_rules(d,{}); self.assertEqual(final_rules(copy.deepcopy(x),{}),x); self.assertIn(r'[^\r\n]',x['rules'][0]['regex'][0])
if __name__=='__main__':unittest.main()
