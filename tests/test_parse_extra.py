"""Regression checks: metadata filters must not swallow visual information."""
import unittest
from datetime import date, timedelta

from backend.query import parse_query


CAMERAS = {"CAM-01": "东门", "CAM-02": "西门", "CAM-03": "广场", "CAM-04": "公园"}


class QueryPrecision(unittest.TestCase):
    def check(self, text, visual="", start="", end="", *, cam="", day="", strict=False):
        self.assertEqual(parse_query(text, CAMERAS), {
            "visual": visual, "camera_id": cam, "date": day,
            "start": start, "end": end, "exclusive": strict,
        })

    def test_lookalike_numbers(self):
        for text in ("白色衣服上有一点红色的人", "个子高一点的黑衣人", "穿着有一点点花纹的衣服",
                     "同一时间有两个人", "2-3人一起走", "3/4袖蓝衬衫", "10-12岁的行人",
                     "穿1号球衣的人", "穿着三点式安全带的人", "跳广场舞的人", "晚一点出现的人",
                     "T恤上有三个点的人", "两个人同时走，一个穿红衣", "黑白条纹外套"):
            with self.subTest(text=text):
                self.check(text, text)
        self.check("有一点红色，下午三点后", "有一点红色", "15:00:00", strict=True)

    def test_keep_counts_and_directions(self):
        for text in ("2个背包的人", "2人骑车", "两个人走路", "前面背包的人", "后面的人",
                     "前排穿黑衣的人", "后座的乘客"):
            with self.subTest(text=text):
                self.check("下午3点" + text, text, "15:00:00", "16:00:00")
        self.check("下午一点穿白衣的人", "穿白衣的人", "13:00:00", "14:00:00")

    def test_camera_names_preserve_verbs(self):
        for text in ("下车的人", "下楼的人", "下雨打伞的人", "下班的人"):
            with self.subTest(text=text):
                self.check("东门" + text, text, cam="CAM-01")
        self.check("公园里的红衣人", "红衣人", cam="CAM-04")
        self.check("东门摄像头（CAM-01）下的白色短袖", "白色短袖", cam="CAM-01")
        self.check("摄像头一号拍到的人", "人", cam="CAM-01")
        self.check("CAM_02 15:30后穿雨衣的人", "穿雨衣的人", "15:30:00", cam="CAM-02", strict=True)
        self.check("东门下楼梯的人，下午三点整", "下楼梯的人", "15:00:00", "15:00:01", cam="CAM-01")
        self.check("东门摄像头3点后背黑包的人", "背黑包的人", "03:00:00", cam="CAM-01", strict=True)
        self.assertEqual(parse_query("A字裙", {"A": "东门"})["visual"], "A字裙")

    def test_trailing_connectors(self):
        for text in ("穿红色上衣，下午三点以后的", "穿红色上衣，下午三点后拍到的",
                     "穿红色上衣，时间为下午三点以后", "穿红色上衣的下午三点之后"):
            with self.subTest(text=text):
                self.check(text, "穿红色上衣", "15:00:00", strict=True)
        self.check("穿红色上衣，东门下午三点以后的", "穿红色上衣", "15:00:00", strict=True, cam="CAM-01")

    def test_exact_and_inclusive_bounds(self):
        self.check("下午三点整", "", "15:00:00", "15:00:01")
        self.check("晚上十一点五十九分五十九秒", "", "23:59:59", "24:00:00")
        self.check("不早于下午3点的红衣人", "红衣人", "15:00:00")
        self.check("不晚于15:00的红衣人", "红衣人", "", "15:00:01")
        self.check("下午3点开始拍到的红衣人", "红衣人", "15:00:00")
        self.check("下午三点整之后的蓝色背包", "蓝色背包", "15:00:00", strict=True)
        self.check("15点前的行人", "行人", "", "15:00:00")
        self.check("15点后的人", "人", "15:00:00", strict=True)

    def test_around(self):
        self.check("下午3点左右的红衣人", "红衣人", "14:45:00", "15:15:00")
        self.check("15:01前后的黑包", "黑包", "14:46:00", "15:16:00")
        self.check("大约在下午4点半的白衣人", "白衣人", "16:15:00", "16:45:00")
        self.check("23:59左右", "", "23:44:00", "24:00:00")
        self.check("凌晨零点左右", "", "00:00:00", "00:15:00")

    def test_spoken_dates_and_clocks(self):
        self.check("昨晚十一点的蓝背包", "蓝背包", "23:00:00", "24:00:00",
                   day=(date.today() - timedelta(days=1)).isoformat())
        self.check("今早七点半前摄像头01的行人", "行人", "", "07:30:00",
                   day=date.today().isoformat(), cam="CAM-01")
        self.check("下午三点五十的红背包", "红背包", "15:50:00", "15:51:00")
        self.check("下午三点多穿红色上衣的人", "穿红色上衣的人", "15:00:00", "16:00:00")
        self.check("早9点至晚5点", "", "09:00:00", "17:00:00")
        self.check("晚上9点到12点", "", "21:00:00", "24:00:00")
        self.check("23:00-00:00", "", "23:00:00", "24:00:00")
        self.check("上午十一点到一点", "", "11:00:00", "13:00:00")
        self.check("下午3点到5点之间，东门摄像头下的白衣人", "白衣人", "15:00:00", "17:00:00", cam="CAM-01")
        self.check("上午9点半到下午三点整", "", "09:30:00", "15:00:00")

    def test_empty_and_filter_only(self):
        for text in ("", "   ？？  ", "全部", "查看全部", "帮我找一下所有图片", "请查一下全部照片"):
            with self.subTest(text=text):
                self.check(text)
        self.check("找一下东门下午3点后拍到的所有图片", "", "15:00:00", cam="CAM-01", strict=True)
        self.check("东门15:00-18:00的照片", "", "15:00:00", "18:00:00", cam="CAM-01")

    def test_conflicts(self):
        for text in ("东门和西门拍到的行人", "晚上10点到凌晨2点", "下午5点到下午3点", "24:01",
                     "下午三点七十分", "2026年2月29日", "上午7点到29点"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_query(text, CAMERAS)


if __name__ == "__main__":
    unittest.main()
