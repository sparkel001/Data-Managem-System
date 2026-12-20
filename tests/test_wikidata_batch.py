"""Offline tests for the batch collector; all responses below are fixtures."""
import io
import json
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_wikidata as c


class Response(io.BytesIO):
    headers=Message()
    headers['Content-Type']='application/sparql-results+json'


class Batch(unittest.TestCase):
    def test_resume_and_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); seeds=root/'seeds.json'
            seeds.write_text(json.dumps([dict(source_id=str(i),source_url=f'https://movie.douban.com/subject/{i}/') for i in range(1,7)]))
            reply=Response(b'{"results":{"bindings":[{"id":{"value":"1"},"film":{"value":"urn:test"}}]}}')
            client=Mock()
            client.open.side_effect=[reply,OSError('offline fixture'),HTTPError(c.ENDPOINT,429,'fixture',{},None)]
            with patch.object(c,'SEEDS',seeds),patch.object(c,'CACHE',root/'cache'),patch.object(c.request,'build_opener',return_value=client),patch.object(c.time,'sleep') as sleep:
                self.assertEqual(c.run(),1)
                sleep.assert_called_once_with(8)
                self.assertEqual(c.run(),1)
                result=json.loads((c.CACHE/'status.json').read_text())
                self.assertEqual(result['cached'],1)
                self.assertEqual(result['matched'],['1'])
                self.assertEqual(len(result['missing']),4)
                self.assertTrue(result['restricted'])
                with self.assertRaises(SystemExit): c.run()
                self.assertEqual(client.open.call_count,3)


if __name__=='__main__':
    unittest.main(verbosity=2)
