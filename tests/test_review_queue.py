"""Semantic and pagination regressions; no image labels, weights or network required."""
import unittest
from unittest.mock import patch
import numpy as np
from backend import engine as e
from backend import service
from tests import test_matching as original

class QueryCases(unittest.TestCase):
    def test_compound_and_actions(self):
        self.assertIn("carrying a bag of bread",e._attributes("一袋长棍面包"))
        self.assertNotIn("carrying a bag",e._attributes("抱着一个面包"))
        self.assertEqual(e._attributes("抱着一本书坐在长凳上读书的人"),["sitting on a bench and reading a book"])
        self.assertEqual(e._attributes("绿色大衣坐着阅读杂志"),["wearing a green coat","sitting down"])
        self.assertIn("holding a coffee cup",e._attributes("拿着咖啡杯"))
        self.assertTrue(e.review_note("咖啡杯"))
        self.assertEqual(e._scene_caption("河边停着一辆蓝色自行车"),"a parked blue bicycle")
        self.assertFalse(e._scene_caption("骑自行车的人停在路边"))
        self.assertFalse(e._scene_caption("推着车经过停放的轿车"))
        self.assertTrue(e.negative_query("有雨衣没撑伞"))
        self.assertEqual(e._attributes("穿灰衣但不拿包"),[])
        self.assertEqual(e._attributes("牵着两只狗"),["walking dogs"])

    def test_count_constraints(self):
        self.assertEqual(e._count_conditions("拿着两把黄伞，还有 3 只小猫"),[("umbrella",2),("cat",3)])
        self.assertFalse(e._count_conditions("两人并排走，打着黄伞"))
        self.assertEqual(e._distinct_counts([("dog",[0,0,.5,.5]),("dog",[0,.01,.5,.51]),
                    ("cat",[0,0,.5,.5]),("dog",[.6,0,1,.5])]),{"dog":2,"cat":1})
        with patch.object(e,"_runtime") as m:
            m.counts.side_effect=lambda path:{"dog":path}
            scores=e._verify_counts("两只狗",[1,2,3],[(.9,0,True),(.8,0,True),(.7,0,False)])
            self.assertEqual([r[2] for r in scores],[False,True,False])
            self.assertEqual(m.counts.call_count,2)
        with patch.object(e,"_runtime") as m:
            m.counts.return_value={"dog":2}
            scores=e._verify_counts("两只狗",list(range(12)),[(.5,0,True)]*12)
            self.assertEqual(sum(r[2] for r in scores),8)
            self.assertEqual(m.counts.call_count,8)

    def test_negation_never_promoted(self):
        with patch.object(e,"_runtime") as m:
            m.encode_text.side_effect=lambda prompts:np.ones((len(prompts),2))
            result=e._rank("穿白衣没戴帽子的行人",np.ones((1,2)),[0,1],[[None]],["img"])
            self.assertFalse(result[0][2])

class Suggestions(unittest.TestCase):
    setUp=original.TestPagination.setUp
    def test_filtering_and_isolation(self):
        def search(**options):
            return service.search(service.Search(batch_id=7,query="没打伞",**options))
        with patch.object(e,"rank",return_value=[(.4,0,False),(.8,0,False),(.6,0,False)]):
            normal=search()
            self.assertEqual(normal["items"],[])
            self.assertEqual(normal["total"],0)
            self.assertEqual(normal["strict_total"],0)
            self.assertEqual([i["id"] for i in normal["suggestions"]],[15,8,26])
            self.assertTrue(all(i["match"]=="weak" and i["box"] is None and "digest" not in i for i in normal["suggestions"]))
            self.assertEqual(search(broad=True)["items"],normal["suggestions"])
            self.assertTrue(normal["review_note"])
            for res in [search(start="14:00"),search(camera_id="other"),search(page=2),search(broad=True)]:
                self.assertEqual(res["suggestions"],[])
        with patch.object(e,"rank",return_value=[(.4,0,False),(.8,0,True),(.6,0,False)]):
            self.assertEqual(search()["suggestions"],[])
