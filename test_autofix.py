# -*- coding: utf-8 -*-
"""V10.1 回归测试：覆盖已发现的所有问题。"""
import copy
import tempfile
import unittest
from pathlib import Path

import re
import json
from clean_rules import direct_url, remove_checksum, prepare, clean, slice_regex, fix_scheme
from dedup_sites import dedup, optimize_search, unique_keys, norm_url
from merge import build, validate_final, strip_comments

RAW = "https://raw.githubusercontent.com/u/r/main/a.json"


class V10(unittest.TestCase):
    def test_proxy_urls(self):
        for host in ("gh-proxy.com", "ghproxy.net", "gh.llkk.cc", "ghfast.top", "ghp.ci", "ghproxy.cn"):
            self.assertEqual(direct_url(f"https://{host}/{RAW}"), RAW)
        self.assertEqual(direct_url("https://ghproxy.net/https:/raw.githubusercontent.com/u/r/main/a.json"), RAW)
        for host in ("fastly.jsdelivr.net", "cdn.jsdmirror.com"):
            self.assertEqual(direct_url(f"https://{host}/gh/u/r@main/a.json"), RAW)
        self.assertEqual(direct_url("https://raw.iqiq.io/u/r/main/a.json"), RAW)
        self.assertEqual(direct_url("https://raw.githubusercontent.com/u/r/refs/heads/main/a.json"), RAW)
        self.assertEqual(direct_url("http://127.0.0.1:9978/proxy?do=live"), "http://127.0.0.1:9978/proxy?do=live")

    def test_no_checksum(self):
        self.assertEqual(remove_checksum("https://x/a.jar;md5;abc"), "https://x/a.jar")
        c = prepare({"spider": "./a.jar;md5;1", "sites": [{"api": "csp_A"}]}, "https://e.org/c.json")
        self.assertEqual(c["sites"][0]["jar"], "https://e.org/a.jar")

    def test_provider_dedup(self):
        d = {"sites": [
            {"key": "a", "type": 1, "api": "https://slapibf.com/api.php/provide/vod/"},
            {"key": "b", "type": 1, "api": "https://beiyong.slapibf.com/api.php/provide/vod/"},
            {"key": "c", "type": 1, "api": "https://api.wujinapi.me/api.php/provide/vod"},
            {"key": "d", "type": 1, "api": "https://api.wujinapi.cc/api.php/provide/vod"},
            {"key": "e", "type": 1, "api": "https://other.org/api.php/provide/vod/?ac=list"},
            {"key": "f", "type": 1, "api": "https://other.org/api.php/provide/vod"}]}
        self.assertEqual(len(dedup(d)), 3)
        self.assertEqual(len(d["sites"]), 3)

    def test_csp_dedup(self):
        d = {"sites": [
            {"key": "a", "type": 3, "api": "csp_Dm84", "jar": "j"},
            {"key": "b", "type": 3, "api": "csp_Dm84", "jar": "j", "ext": "https://dm84.net"},
            {"key": "c", "type": 3, "api": "csp_X", "jar": "j1"},
            {"key": "d", "type": 3, "api": "csp_X", "jar": "j2"}]}
        dedup(d)
        self.assertEqual([s["key"] for s in d["sites"]], ["b", "c", "d"])

    def test_live_parse_dedup(self):
        d = {"lives": [{"name": "a", "url": "https://x.org/l.m3u"},
                       {"name": "b", "url": "http://127.0.0.1:9978/proxy?do=live&url=https://x.org/l.m3u", "epg": "e"}],
             "parses": [{"name": "1", "type": 1, "url": "https://p/?url=", "ext": {"flag": ["qq"]}},
                        {"name": "2", "type": 1, "url": "https://p/?url=", "ext": {"flag": ["qq", "mgtv"]}}]}
        dedup(d)
        self.assertEqual(len(d["lives"]), 1)
        self.assertEqual(d["lives"][0]["epg"], "e")
        self.assertEqual(d["parses"][0]["ext"]["flag"], ["qq", "mgtv"])

    def test_rules(self):
        d = {"doh": [{"name": "a", "url": "https://dns.quad9.net/dns-quer"},
                     {"name": "b", "url": "https://dns.quad9.net/dns-query"},
                     {"name": "x", "hosts": ["bfzy"], "regex": ["#EXT-X-DISCONTINUITY.*"]}],
             "proxy": ["raw.githubusercontent.com", "a.com"],
             "rules": [{"name": "proxy", "hosts": ["b.com", "m=n"]},
                       {"name": "AI", "hosts": ["http"], "rules": [{"regexp": "AI"}], "disable": ["x"]},
                       {"name": "AI-2", "hosts": ["http"], "rules": [{"regexp": "AI"}], "disable": ["y"]},
                       {"name": "AI2", "hosts": ["http"], "rules": [{"regexp": "AI2"}]},
                       {"name": "m1", "hosts": ["magnet"], "regex": ["裸聊", "澳门"]},
                       {"name": "m2", "hosts": ["magnet"], "regex": ["裸聊", "UUE29"]},
                       {"name": "c", "hosts": ["h"], "script": ["document.querySelector('a').click()"]}]}
        clean(d)
        self.assertEqual(len(d["doh"]), 1)
        self.assertEqual(d["proxy"], ["a.com", "b.com"])
        self.assertEqual(d["hosts"], ["m=n"])
        ai = [r for r in d["rules"] if "rules" in r]
        self.assertEqual(len(ai), 2)
        self.assertEqual(ai[0]["disable"], ["x", "y"])
        mag = [r for r in d["rules"] if r.get("hosts") == ["magnet"]]
        self.assertEqual(mag[0]["regex"], ["裸聊", "UUE29"])
        self.assertTrue(d["rules"][-1]["script"][0].startswith("try{"))
        self.assertEqual(clean(copy.deepcopy(d)), d)

    def test_build_idempotent_and_safety(self):
        cfg = {"spider": "https://e.org/s.jar", "sites": [
            {"key": "a", "type": 1, "api": "https://slapibf.com/api.php/provide/vod/"},
            {"key": "z", "name": "萝莉", "type": 1, "api": "https://z.org/api.php/provide/vod/"},
            {"key": "n", "type": 3, "api": "csp_A", "ext": {"json": "https://e.org/a.jsonnull"}},
            {"key": "l", "type": 3, "api": "./missing.py"},
            {"key": "t", "name": "配置中心", "type": 3, "api": "csp_Config", "searchable": 1}],
            "warningText": "x"}
        with tempfile.TemporaryDirectory() as root:
            out, _, bad = build([prepare(cfg, "local.json")], {}, Path(root))
            self.assertEqual({b["reason"].split(":")[0] for b in bad},
                             {"child safety", "EXT URL ends with null", "missing local dependency"})
            self.assertEqual(out["sites"][-1]["searchable"], 0)
            self.assertNotIn("warningText", out)
            validate_final(out)
            again, _, _ = build([copy.deepcopy(out)], {}, Path(root))
            self.assertEqual(again, out)

    def test_unique_keys_and_comments(self):
        d = {"sites": [{"key": "a"}, {"key": "a"}]}
        unique_keys(d)
        self.assertEqual(d["sites"][1]["key"], "a_2")
        self.assertEqual(strip_comments('{"u":"http://a\\\\"} // c'), '{"u":"http://a\\\\"} ')


class V101(unittest.TestCase):
    """V10.1：针对上一版成品中实际出现的缺陷。"""

    def test_double_scheme(self):
        url = "https://https://raw.githubusercontent.com/YanG-1989/m3u/main/a.m3u"
        fixed = direct_url(url)
        self.assertEqual(fixed, "https://raw.githubusercontent.com/YanG-1989/m3u/main/a.m3u")
        self.assertEqual(direct_url(fixed), fixed)
        self.assertEqual(fix_scheme("http://https://a.org/x"), "https://a.org/x")

    def test_single_slice_regex(self):
        m3u = "#EXTINF:3,\nok1.ts\n#EXTINF:3,\nadjump01.ts\n#EXTINF:3,\nok2.ts\n"
        pat = slice_regex(r"#EXTINF.*?\s+.*?adjump.*?\.ts\s+")
        out = re.sub(pat, "", m3u)
        self.assertIn("ok1.ts", out)
        self.assertIn("ok2.ts", out)
        self.assertNotIn("adjump", out)
        self.assertIsNone(slice_regex(r"#EXTINF.*?\s+.*?1o.*?\.ts\s+"))
        self.assertIsNone(slice_regex(r"#EXTINF:2\.933333,[\s\S].*?\.ts"))
        self.assertEqual(slice_regex(pat), pat)

    def test_slice_rule_regroup_and_selectors(self):
        d = {"rules": [
            {"name": "暴风", "hosts": ["bfzy", "bf", "c1"], "regex": [r"#EXTINF.*?\s+.*?adjump.*?\.ts\s+"]},
            {"name": "暴风广告", "hosts": ["bfzy", "bfbfvip"], "regex": [r"#EXTINF.*?\s+.*?adjump.*?\.ts"]},
            {"name": "量子", "hosts": ["vip.lz"], "regex": [r"#EXTINF.*?\s+.*?1o.*?\.ts\s+"]},
            {"name": "饭团", "hosts": ["freeok"], "script": ['document.querySelector("#playleftiframe").click()']},
            {"name": "毛驴", "hosts": ["m"], "script": ["document.getElementsByClassName('swal-buttonswal-button--confirm')[0].click()"]}]}
        clean(d)
        slices = [r for r in d["rules"] if r.get("regex")]
        self.assertEqual(len(slices), 1)
        self.assertEqual(slices[0]["hosts"], ["bfzy", "bfbfvip"])
        text = json.dumps(d, ensure_ascii=False)
        self.assertNotIn("playleftiframe", text)
        self.assertNotIn("swal-buttonswal", text)
        self.assertEqual(clean(json.loads(text)), d)

    def test_port_and_header_kept(self):
        self.assertNotEqual(norm_url("http://a.org:8080/x"), norm_url("http://a.org:9090/x"))
        d = {"parses": [{"name": "1", "type": 1, "url": "https://p/?u=", "header": {"A": "1"}},
                        {"name": "2", "type": 1, "url": "https://p/?u=", "header": {"A": "2"}}]}
        dedup(d)
        self.assertEqual(len(d["parses"]), 2)

    def test_validate_rejects_regressions(self):
        base = {"sites": [{"key": "a", "api": "https://x.org/api", "type": 1}]}
        for bad in ({"lives": [{"url": "https://https://x.org/a.m3u"}]},
                    {"rules": [{"hosts": ["x"], "regex": [r"#EXTINF.*?\s+.*?ad.*?\.ts"]}]},
                    {"rules": [{"hosts": ["x"], "script": ["#playleftiframe"]}]}):
            with self.assertRaises(ValueError):
                validate_final({**base, **bad})


if __name__ == "__main__":
    unittest.main()
