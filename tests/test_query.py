"""Offline checks for metadata imports and Chinese search filters."""
import unittest
from datetime import date, timedelta

from backend.query import metadata, parse_csv, parse_query


CAMERAS = {"CAM-01": "东门", "CAM-02": "西门", "CAM-03": "东门广场"}


class SearchTests(unittest.TestCase):
    def check(self, text, visual, *, camera_id="", date="", start="", end="", exclusive=False):
        self.assertEqual(parse_query(text, CAMERAS), dict(
            visual=visual, camera_id=camera_id, date=date, start=start, end=end, exclusive=exclusive))

    def test_acceptance_examples(self):
        for text in ("穿黄色雨衣的人", "拉着银色行李箱的人", "穿红外套、背黑色双肩包的人",
                     "穿白色短袖、戴蓝色帽子的人", "穿绿色上衣、手里拿着纸袋的人",
                     "人群中穿蓝外套、撑红伞的人", "两人并排走，其中穿白衣的人背着黄包"):
            with self.subTest(text=text):
                self.check(text, text)
        self.check("下午 3 点后穿红外套的人", "穿红外套的人", start="15:00:00", exclusive=True)
        self.check("东门摄像头下推自行车的人", "推自行车的人", camera_id="CAM-01")
        self.check("西门上午 9 点到 11 点背蓝色双肩包的人", "背蓝色双肩包的人",
                   camera_id="CAM-02", start="09:00:00", end="11:00:00")

    def test_clear_only_the_filters(self):
        self.check("帮我找一下下午3点以后，东门穿红色外套、背黑色双肩包的人。",
                   "穿红色外套、背黑色双肩包的人", start="15:00:00", exclusive=True, camera_id="CAM-01")
        self.check("东门下午 3 点后，穿红外套、背黑色双肩包的人", "穿红外套、背黑色双肩包的人",
                   camera_id="CAM-01", start="15:00:00", exclusive=True)
        self.check("找一下在东门广场的行人", "行人", camera_id="CAM-03")
        self.check("请帮我查一下今天上午东门", "", date=date.today().isoformat(),
                   start="00:00:00", end="12:00:00", camera_id="CAM-01")
        self.check("", "")

    def test_camera_id(self):
        for prefix in ("CAM-01", "cam01", "1号摄像头下", "摄像头 CAM-01", "一号摄像头下"):
            with self.subTest(prefix=prefix):
                self.check(prefix + "，背蓝包的人", "背蓝包的人", camera_id="CAM-01")
        self.assertEqual(parse_query("穿1号球衣的人", {"1": "广场"})["visual"], "穿1号球衣的人")
        self.check("CAM-99的红衣人", "红衣人", camera_id="CAM-99")

    def test_dates(self):
        for text in ("2026-12-18", "2026年12月18日", "2026/12/18", "二〇二六年十二月十八号"):
            with self.subTest(text=text):
                self.check(text + "下午三点半以前的红雨伞", "红雨伞", date="2026-12-18", end="15:30:00")
        self.check("二月二十九日西门的蓝包", "蓝包", date="02-29", camera_id="CAM-02")
        self.check("12-18下午三点的红衣", "红衣", date="12-18", start="15:00:00", end="16:00:00")
        self.check("昨天的白色货车", "白色货车", date=(date.today()-timedelta(days=1)).isoformat())

    def test_time_ranges(self):
        for text, start, end in [
            ("从下午三点到五点半", "15:00:00", "17:30:00"),
            ("１５：００－１７：３０", "15:00:00", "17:30:00"),
            ("早上九点至下午两点", "09:00:00", "14:00:00"),
            ("十点三刻到十二点一刻", "10:45:00", "12:15:00"),
            ("上午9到11点", "09:00:00", "11:00:00"),
            ("14:20:32~15:30:55", "14:20:32", "15:30:55"),
            ("下午三点", "15:00:00", "16:00:00"),
            ("15:00", "15:00:00", "15:01:00"),
            ("晚上十一点", "23:00:00", "24:00:00"),
            ("晚上12点", "00:00:00", "01:00:00"),
            ("中午一点", "13:00:00", "14:00:00"),
            ("下午", "12:00:00", "18:00:00"),
        ]:
            with self.subTest(text=text):
                self.check(text + "的黄雨衣", "黄雨衣", start=start, end=end)

    def test_open_ranges(self):
        self.check("晚于15:30:01的行人", "行人", start="15:30:01", exclusive=True)
        self.check("早于上午10点的人", "人", end="10:00:00")
        self.check("15点起撑红伞的人", "撑红伞的人", start="15:00:00")
        self.check("下午三点后，五点前撑红伞的人", "撑红伞的人", start="15:00:00", end="17:00:00", exclusive=True)
        self.check("9-11点戴红帽的人", "戴红帽的人", start="09:00:00", end="11:00:00")

    def test_whitespace_and_boundaries(self):
        self.check("2026/12/18 15:30:15 - 16:23:56 CAM-02 白色短袖", "白色短袖",
                   date="2026-12-18", start="15:30:15", end="16:23:56", camera_id="CAM-02")
        self.check("9:00到11:00 CAM-01的图片", "", start="09:00:00", end="11:00:00", camera_id="CAM-01")
        self.check("下午3点后红衣，东门，黑包", "红衣，黑包", camera_id="CAM-01", start="15:00:00", exclusive=True)
        self.check("找一下在下午三点之后出现在东门的白色轿车", "白色轿车",
                   start="15:00:00", exclusive=True, camera_id="CAM-01")
        self.check("red coat", "red coat")
        self.check("拉着1.5米长的行李箱", "拉着1.5米长的行李箱")

    def test_invalid_conditions(self):
        for text in ("2025年2月29日的图片", "13月1日的行人", "25点", "12:75:00", "上午7点到29点"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_query(text, CAMERAS)


class ImportTests(unittest.TestCase):
    def test_csv(self):
        raw = "filename,captured_at,camera_id,camera_name,metadata_source\r\n照片1.jpg,2026-12-18 15:32:00,CAM-01,东门,模拟示例\r\n"
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            with self.subTest(encoding=encoding):
                row = parse_csv(raw.encode(encoding))["照片1.jpg"]
                self.assertEqual(metadata("照片1.jpg", "", row, {}), dict(
                    captured_at="2026-12-18 15:32:00", camera_id="CAM-01", camera_name="东门",
                    metadata_source="模拟示例"))

    def test_chinese_csv(self):
        rows = parse_csv('文件名,拍摄时间,摄像头编号,摄像头名称\n"相册/图,片.jpg",2026/2/1 9:30,CAM-01,东门\n'.encode())
        row = rows["图,片.jpg"]
        self.assertEqual(metadata("图,片.jpg", "", row, None), dict(
            captured_at="2026-02-01 09:30:00", camera_id="CAM-01", camera_name="东门", metadata_source="CSV"))

    def test_import_field_priority(self):
        f = "CAM01_20261218_153216.jpg"
        defaults = dict(captured_at="2025-08-01T10:05", camera_id="CAM02", camera_name="西门")
        exif = "2025:10:03 14:08:09"
        self.assertEqual(metadata(f, exif, {}, defaults), dict(
            captured_at="2026-12-18 15:32:16", camera_id="CAM01", camera_name="", metadata_source="文件名"))
        self.assertEqual(metadata(f, exif, {"captured_at": "2025-01-02 03:04:05"}, defaults)["captured_at"],
                         "2025-01-02 03:04:05")
        self.assertEqual(metadata("室内.png", exif, {}, defaults)["captured_at"], "2025-10-03 14:08:09")
        self.assertEqual(metadata("室内.png", "", {}, defaults)["captured_at"], "2025-08-01 10:05:00")
        self.assertEqual(metadata("IMG_1.png", "", {}, {}), dict(
            captured_at="", camera_id="", camera_name="", metadata_source=""))
        self.assertEqual(metadata("IMG_20261218_153216.jpg", "", {}, {})["camera_id"], "")
        self.assertEqual(metadata("室内.png", "", {"camera_name": "东门"}, defaults)["camera_id"], "")

    def test_bad_csv(self):
        for raw in ("camera_id,camera_name\n1,东门", "filename,camera_id\nx.jpg,1\nX.JPG,1",
                    "filename,camera_id\nx.jpg,1,2", "filename,camera_id\n,1"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_csv(raw.encode())
        with self.assertRaises(ValueError):
            metadata("a.jpg", "", {"captured_at": "2026-02-30 00:00:00"}, {})


if __name__ == "__main__":
    unittest.main()
