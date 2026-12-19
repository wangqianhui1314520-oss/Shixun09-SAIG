"""Invariants independent of model quality or filenames. No GPU/network needed."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import numpy as np
from backend import engine, service, storage


class TestMatching(TestCase):
    def test_prompts(self):
        for phrase in ["穿红外套背黑色双肩包", "红色外套背着一个黑包", "穿红外套、背黑色双肩背包"]:
            self.assertEqual(engine._attributes(phrase), ["wearing a red jacket", "carrying a black backpack"])
        self.assertEqual(engine._attributes("不要红外套"), [])
        self.assertEqual(engine._attributes("没有背包的人"), [])
        self.assertEqual(engine._attributes("戴白帽子穿蓝衣服的人"), ["wearing a white hat", "wearing a blue top"])
        self.assertEqual(engine._attributes("推着一辆自行车"), [engine.PUSH])
        self.assertEqual(engine._attributes("骑车"), [engine.RIDE])

    def test_patterns(self):
        self.assertEqual(engine._attributes("黄白条纹伞"), ["holding a yellow and white striped umbrella"])
        self.assertEqual(engine._attributes("黑白相间的条纹T恤"), ["wearing a black and white striped t-shirt"])
        self.assertEqual(engine._attributes("浅蓝色背带裤"), ["wearing light blue overalls"])
        self.assertFalse(any(engine._generic_tops(["wearing a green tank top"])))

    def test_bad_offsets(self):
        with self.assertRaises(ValueError):
            engine.rank("伞", np.ones((2,engine.DIM)), [0,1], [[None]], ["file"])

    def test_split_people(self):
        # Full frame and two equal-sized subjects: only per-subject views can pass.
        bounds = [[None, (.1,.15,.41,.96), (.57,.15,.86,.94)]]
        shortlist = engine._shortlist(np.array([[.9,.9],[.3,.2],[.22,.25]]),
                                      [0,3], bounds, ["path"], ["wearing a hat"])
        self.assertEqual({i[2] for i in shortlist}, {1,2})
        self.assertTrue(all(i[3][1] for i in shortlist))

    def test_cache_layout_and_replacement(self):
        with mock.patch.object(engine, "_rank_cache", engine.OrderedDict()), \
                mock.patch.object(engine, "load"), mock.patch.object(engine, "_rank") as rank:
            mat = np.zeros((2, engine.DIM))
            for paths in (["a","b"], ["a","b"], ["b","a"], ["a","c"]):
                engine.rank("伞", mat, [0,1,2], [[None],[None]], paths)
            self.assertEqual(rank.call_count, 3)


class TestPagination(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(storage, "DB", Path(tmp.name)/"test.sqlite3")
        patch.start()
        self.addCleanup(patch.stop)
        enc = np.zeros((1,engine.DIM),dtype="<f4").tobytes()
        with storage.db() as c:
            c.executescript(storage.SCHEMA)
            c.execute("INSERT INTO batches VALUES(7,'batch','2026-01-01',0)")
            for i in (8,15,26):
                c.execute("INSERT INTO assets VALUES (?,50,50,?,?,'[null]','.png')",
                          (str(i), engine.VERSION, enc))
                c.execute("INSERT INTO images VALUES (?,7,?,?,'2026-01-01 12:00:00','CAM-01','东门','',0)",
                          (i, str(i), str(i)))

    def test_filter_then_paginate_and_correspond(self):
        def request(**options):
            return service.search(service.Search(batch_id=7,query="红外套",size=1,**options))
        # SQL input ids 26,15,8. Weak candidate has a misleadingly high cosine score.
        with mock.patch.object(engine, "rank", return_value=[(.98,0,False),(.31,0,True),(.42,0,True)]):
            first, second, weak = request(), request(page=2), request(page=3,broad=True)
            self.assertEqual((first["pool_total"],first["strict_total"],first["total"]), (3,2,2))
            self.assertEqual([r["items"][0]["id"] for r in (first,second,weak)], [8,15,26])
            self.assertEqual(weak["total"], 3)
            self.assertEqual(weak["items"][0]["ref"], "SX_000026")
            self.assertEqual(weak["items"][0]["match"], "weak")
            self.assertIsNone(weak["items"][0]["box"])
            self.assertEqual(request(page=3)["items"], [])
            self.assertNotIn("digest", first["items"][0])
        with mock.patch.object(engine, "rank", return_value=[(.1,0,False)]*3):
            self.assertEqual(request()["total"], 0)
            self.assertEqual(request(broad=True)["total"], 3)

    def test_metadata_only(self):
        with mock.patch.object(engine,"rank",side_effect=AssertionError):
            res = service.search(service.Search(batch_id=7, query="东门", size=2))
            self.assertEqual([r["id"] for r in res["items"]], [26,15])
            self.assertTrue(all(r["match"] is None for r in res["items"]))
            self.assertEqual(res["total"], 3)
            self.assertEqual(service.search(service.Search(batch_id=7, start="13:00"))["pool_total"], 0)
