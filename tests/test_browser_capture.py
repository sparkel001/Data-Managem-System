"""Offline DOM fixtures. All strings and IDs are structural test tokens."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from parse_douban_html import parse

PAGE="""<html><head><link rel="canonical" href="https://movie.douban.com/subject/99999999/">
<meta property="og:title" content="TITLE_TOKEN"></head><body><div id="info">
<a rel="v:directedBy" href="/celebrity/999991/">DIRECTOR</a>
<a rel="v:starring" href="/celebrity/999992/">ACTOR</a>
<span property="v:genre">TAG</span><span property="v:initialReleaseDate">2000-01-02</span></div>
<div id="link-report"><span property="v:summary">SHORT...</span><span class="all hidden">FULL TOKEN</span></div>
<b property="v:average">8.0</b><span property="v:votes">123</span>
<div class="comment-item" data-cid="999993"><span class="comment-info"><a>AUTHOR</a></span>
<span class="short">REVIEW</span></div></body></html>"""


class CaptureTests(unittest.TestCase):
    def test_batch(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); raw=root/'raw'; raw.mkdir()
            page=raw/'one.html'; page.write_text(PAGE,encoding='utf-8')
            def batch():
                result=subprocess.run([sys.executable,str(ROOT/'scripts/parse_douban_html.py'),str(raw),
                                       '--output',str(root/'out')],capture_output=True,text=True)
                output=sorted((root/'out').iterdir())[-1]
                return result.returncode,json.loads((output/'quality.json').read_text(encoding='utf-8'))
            row,_=parse(page)
            self.assertEqual((row['title'],row['source_id'],row['release_year'],row['synopsis']),
                             ('TITLE_TOKEN','99999999',2000,'FULL TOKEN'))
            self.assertEqual([(p['name'],p['billing_order']) for p in row['people']],[('DIRECTOR',1),('ACTOR',1)])
            self.assertEqual((row['tags'],row['source_score'],row['vote_count']),(['TAG'],'8.0',123))
            self.assertEqual(row['external_reviews'][0]['content'],'REVIEW')
            self.assertEqual(batch()[0],0)
            (raw/'duplicate.htm').write_text(PAGE,encoding='utf-8')
            status,q=batch()
            self.assertNotEqual(status,0)
            self.assertEqual(q['duplicate_source_ids'],{'99999999':2})
            self.assertEqual(q['eligible'],0)

    def test_saved_title_and_empty_comment_placeholder(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)/'capture.html'
            page = PAGE.replace('<head>', '<head><title>TITLE_TOKEN (豆瓣)</title>').replace(
                '<body>', '<body><h1 property="v:itemreviewed">TITLE_TOKEN ORIGINAL</h1>').replace(
                '</body>', '<div class="comment-item">placeholder</div></body>')
            p.write_text(page,encoding='utf-8')
            row,_ = parse(p)
            self.assertEqual((row['title'],row['original_title']),('TITLE_TOKEN','ORIGINAL'))
            self.assertEqual(len(row['external_reviews']),1)

    def test_missing_identity_and_list(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'missing.html'
            p.write_text(PAGE.replace('/celebrity/999991/','/unknown/'),encoding='utf-8')
            row,notes=parse(p)
            self.assertIsNone(row['people'][0]['source_person_id'])
            self.assertTrue(notes)
        with self.assertRaises(ValueError):
            archive=ROOT/'tests/fixtures/top250/index.html'
            parse(archive if archive.exists() else ROOT/'tests/fixtures/list.html')

if __name__=='__main__':
    unittest.main(verbosity=2)
