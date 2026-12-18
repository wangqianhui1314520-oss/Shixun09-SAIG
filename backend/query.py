"""Deterministic, local Chinese filters and still-image metadata import."""
import csv
import io
import re
from datetime import date, datetime, timedelta


_NUM = r"(?:\d{1,2}|[〇零一二两三四五六七八九十]{1,3})"
_DIGITS = str.maketrans("〇零一二两三四五六七八九", "001223456789")
_DATE = re.compile(
    rf"(?:([\d〇零一二三四五六七八九]{{4}})\s*年\s*)?({_NUM})\s*月\s*({_NUM})\s*[日号]?"
    r"|(?<!\d)(?:(\d{4})[-/.])?(\d{1,2})(?(4)[-/.]|[-/])(\d{1,2})"
    r"(?![\d:时点岁米人个位名只辆把件双条组排楼袖袋顶张套])"
    r"|(今天|今日|昨天|昨日|前天)"
)
_PERIODS = {
    "凌晨": (0, 6), "清晨": (5, 8), "早上": (6, 9), "早晨": (6, 9), "上午": (0, 12),
    "中午": (11, 14), "下午": (12, 18), "傍晚": (17, 19), "晚上": (18, 24), "夜间": (18, 24),
    "夜里": (18, 24), "午夜": (0, 1),
}
_PERIOD = "(?:" + "|".join(_PERIODS) + ")"
# Bare minute numbers are allowed in “三点十五”, but not “三点两个人”.
_MINUTES = r"(?:\d{1,2}|[零〇一二三四五六][十〇零一二三四五六七八九]{1,2}|十[一二三四五六七八九]?)"
_FRACTION = rf"(?:半|一刻|三刻|{_NUM}分(?:{_NUM}秒)?|{_MINUTES}(?![\d岁米人个名位只辆把件双条组排楼袖袋顶张套号]))"
_CLOCK = rf"{_PERIOD}?{_NUM}(?::\d{{1,2}}(?::\d{{1,2}})?|[点时](?!式|间)(?:钟|{_FRACTION})?)(?!方向)"
_BEFORE = r"(?:之前|以前|前(?!面|排|座|后|方|景|行|往|门))"
_AFTER = r"(?:以后|之后|后(?!面|排|座|方|门|脑))"
_RANGE = re.compile(
    rf"(?<!\d)(?:从|在)?({_CLOCK}|{_PERIOD}?{_NUM})整?({_AFTER})?"
    rf"(?:到|至|[-~—–]|(?<=后)[，,]?)({_CLOCK})整?(?:之间|期间|{_BEFORE})?"
)
_SINGLE = re.compile(
    rf"(?<!\d)(不晚于|不早于|晚于|早于|从|大约在?|大概在?|约在?)?"
    rf"({_CLOCK})(整|多(?![人个位名]))?({_AFTER}|{_BEFORE}|起|开始|左右|前后)?"
)
_PUNCT = " \t，,。！？?!、；;：:“”「」"


def _number(value: str) -> int:
    n = value.translate(_DIGITS)
    if "十" not in n:
        return int(n)
    tens, _, ones = n.partition("十")
    if len(tens) > 1 or len(ones) > 1 or "十" in ones:
        raise ValueError("请检查日期或时间中的中文数字")
    return int(tens or 1) * 10 + int(ones or 0)


def _get_date(m: re.Match) -> str:
    if m[7]:
        delta = {"前天": 2, "昨天": 1, "昨日": 1}.get(m[7], 0)
        return (date.today() - timedelta(days=delta)).isoformat()
    year, month, day = m.groups()[0:3] if m[2] else m.groups()[3:6]
    try:
        value = date(_number(year) if year else 2000, _number(month), _number(day))
    except ValueError as exc:
        raise ValueError(f"无效日期：{m[0]}") from exc
    return value.isoformat() if year else value.strftime("%m-%d")


def _hms(seconds: int) -> str:
    hours, tail = divmod(seconds, 3600)
    return f"{hours:02d}:{tail // 60:02d}:{tail % 60:02d}"


def _clock(text: str, inherited: str = "") -> tuple[int, int, str]:
    """Return seconds since midnight, input precision and period for range inheritance."""
    period = next((p for p in _PERIODS if text.startswith(p)), "")
    token = text.removeprefix(period).rstrip("钟")
    for word, minute in (("半", "30分"), ("一刻", "15分"), ("三刻", "45分")):
        token = token.replace(word, minute)
    parts = [_number(p) for p in re.split("[点时:分秒]", token) if p]
    precision = (3600, 60, 1)[len(parts) - 1]
    hour, minute, second = (parts + [0, 0])[:3]
    period = period or inherited
    if period in ("下午", "晚上", "傍晚", "夜间", "夜里") and 0 < hour < 12:
        hour += 12
    elif period == "中午" and 0 < hour < 6:
        hour += 12
    elif period in ("凌晨", "晚上", "夜间", "夜里", "午夜") and hour == 12:
        hour = 0
    if minute >= 60 or second >= 60 or hour > 24 or (hour == 24 and (minute or second)):
        raise ValueError(f"无效时间：{text}")
    return hour * 3600 + minute * 60 + second, precision, period


def _is_time(m: re.Match) -> bool:
    """Do not turn a description such as '有一点红' into a 1 a.m. filter."""
    if m[1] or m[3] or m[4]:
        return True
    if m[2] in {"一点", "1点", "一时", "1时"}:
        left = m.string[:m.start()].rstrip()
        right = m.string[m.end():].lstrip()
        return (not left or left[-1] in _PUNCT + "在于") and (
            not right or right[0] in _PUNCT + "的"
        )
    return True


def _time_filter(text: str, result: dict) -> str:
    if m := _RANGE.search(text):
        start, _, period = _clock(m[1])
        end, _, _ = _clock(m[3], period)
        if end == 0 and start > 0:
            end = 86400  # 23:00–00:00, 晚上九点至十二点
        elif (period in {"上午", "早上", "早晨"} and 9 * 3600 <= start <= 12 * 3600
              and end < 6 * 3600 and not re.match(_PERIOD, m[3])):
            end += 12 * 3600  # 上午十一点到一点
        if end <= start:
            raise ValueError("结束时间应晚于开始时间，跨日请分段检索")
        result.update(start=_hms(start), end=_hms(end), exclusive=bool(m[2]))
    elif m := next((hit for hit in _SINGLE.finditer(text) if _is_time(hit)), None):
        start, precision, _ = _clock(m[2])
        if m[1] == "不晚于":
            result["end"] = _hms(min(start + 1, 86400))
        elif m[1] == "早于" or m[4] in ("之前", "以前", "前"):
            result["end"] = _hms(start)
        elif m[1] == "晚于" or m[4] in ("以后", "之后", "后"):
            result.update(start=_hms(start), exclusive=True)
        elif m[4] in ("起", "开始") or m[1] in ("从", "不早于"):
            result["start"] = _hms(start)
        elif m[4] in ("左右", "前后") or m[1]:
            # Approximate times: show the actual ±15 minute bounds in the UI.
            result.update(start=_hms(max(0, start - 900)), end=_hms(min(86400, start + 900)))
        else:
            if start == 86400:
                raise ValueError("请选择 00:00 到 24:00 之间的时间")
            if m[3] == "整":
                precision = 1
            result.update(start=_hms(start), end=_hms(start + precision))
    elif m := re.search(_PERIOD, text):
        start, end = _PERIODS[m[0]]
        result.update(start=_hms(start * 3600), end=_hms(end * 3600))
    else:
        return text
    left = re.sub(r"(?:拍摄)?时间(?:为|是|在|:)?$", "", text[:m.start()])
    return left + " " + text[m.end():]


def _camera_filter(text: str, cameras: dict[str, str], result: dict) -> str:
    # Resolve longer names first ("东门广场" before "东门"). Numeric IDs
    # require an explicit camera word so clothing numbers stay in the visual query.
    text = re.sub(rf"({_NUM})(?=号(?:摄像头|机位))", lambda m: str(_number(m[1])), text)
    text = re.sub(rf"(摄像头|机位)({_NUM})号", lambda m: m[1] + str(_number(m[2])), text)
    aliases = {}
    for ident, name in cameras.items():
        if not ident:
            continue
        for value in (ident, name or ""):
            key = re.sub(r"\s+", "", value).lower()
            if key and not key.isdigit():
                aliases.setdefault(key, set()).add(ident)
        if suffix := re.fullmatch(r"(?:cam[-_ ]?)?(\d{1,8})", ident, re.I):
            for n in (suffix[1], str(int(suffix[1]))):
                for alias in (f"cam{n}", f"cam-{n}", f"cam_{n}", f"{n}号摄像头", f"摄像头{n}", f"{n}号机位", f"机位{n}"):
                    aliases.setdefault(alias, set()).add(ident)
    lowered = text.lower()
    for alias in sorted(aliases, key=len, reverse=True):
        if alias not in lowered:
            continue
        pattern = re.escape(alias)
        if alias[0].isascii() and alias[0].isalnum():
            pattern = r"(?<![a-zA-Z0-9])" + pattern
        if alias[-1].isascii() and alias[-1].isalnum():
            pattern += r"(?![a-zA-Z0-9])"
        if m := re.search(pattern, text, re.I):
            left, right = text[:m.start()], text[m.end():]
            if alias == "广场" and right.startswith("舞"):
                continue
            if alias.startswith(("摄像头", "机位")) and re.match(r"[点时月年]|:\d", right):
                continue  # “东门摄像头3点” is not camera 3
            if len(alias) == 1 and (left or right) and not (
                re.search(r"(摄像头|机位|点位):?$", left) or right.startswith(("摄像头", "机位", "点位"))
            ):
                continue
            if len(aliases[alias]) > 1:
                raise ValueError(f"多个点位匹配“{alias}”，请指定摄像头编号")
            camera = next(iter(aliases[alias]))
            if result["camera_id"] and result["camera_id"] != camera:
                raise ValueError("一次只能查询一个摄像头，请分别检索")
            result["camera_id"] = camera
            if left.endswith(("(", "（")) and right.startswith((")", "）")):
                left, right = left[:-1], right[1:]
            marker = ("摄像头", "机位", "点位")
            explicit = left.endswith(marker) or right.startswith(marker) or alias.endswith(marker)
            left = re.sub(r"(?:出现在|位于|经过|在)?(?:摄像头|机位|点位)?[:：]?$", "", left)
            right = re.sub(r"^(?:摄像头|机位|点位)?(?:下方|处|里面?|上(?=的))?", "", right)
            if explicit:
                right = re.sub(r"^下(?![午雨雪车楼班坡台桥])", "", right)
            text = left + " " + right
            lowered = text.lower()
    # Never silently broaden an explicit unknown camera ID to all cameras.
    if m := re.search(r"(?<![A-Za-z0-9])cam[-_]?\d+(?![A-Za-z0-9])", text, re.I):
        if result["camera_id"] and result["camera_id"].lower() != m[0].lower():
            raise ValueError("一次只能查询一个摄像头，请分别检索")
        result["camera_id"] = m[0].upper()
        return text[:m.start()] + " " + text[m.end():]
    return text


def _compact(text: str) -> str:
    # Preserve boundaries in "2026-12-18 15:00", "15:00 CAM-01" and Latin phrases.
    text = re.sub(r"\s+", " ", text.strip(_PUNCT))
    return re.sub(r"(?<![A-Za-z0-9]) | (?![A-Za-z0-9])", "", text)


def parse_query(text: str, cameras: dict[str, str]) -> dict:
    """Separate the visual text from exact filters, using a half-open time range."""
    result = dict(visual="", camera_id="", date="", start="", end="", exclusive=False)
    text = text.translate(str.maketrans("０１２３４５６７８９：－～", "0123456789:-~"))
    text = re.sub(r"(?<=\d)T(?=\d{1,2}:)", " ", _compact(text))
    text = re.sub(r"(?i)(?<![a-z0-9])cam (?=\d)", "CAM", text)
    text = re.sub(r"^请?(?:帮我|给我)?(?:查找|查询|搜索|检索|查看|查|找)(?:一下|出|找)?", "", text)
    text = _camera_filter(text, cameras, result)
    text = re.sub(r"([今昨])([早晨晚夜])上?", lambda m: m[1] + "天" + (
        "早上" if m[2] in "早晨" else "晚上"), text)
    text = re.sub(rf"([早晚])(?!一点)(?={_NUM}[点时:])", r"\1上", text)
    if m := _DATE.search(text):
        result["date"] = _get_date(m)
        text = text[:m.start()] + " " + text[m.end():]
    text = _time_filter(text, result)
    if any(result.values()):
        # Removed filters leave spaces: clean their connectors, not visual words.
        text = re.sub(r"(?:从|在) +", " ", text)
        text = re.sub(r" +(?:拍摄到|拍到|拍摄)?的(?:图片|照片)?$|的 +$", "", text)
        text = re.sub(r"([,，、]) +的", r"\1", text)
        text = re.sub(r"^(?:拍摄到|拍到|拍摄|出现)?的", "", _compact(text)).strip(_PUNCT)
        text = re.sub(r"(?:在|从)$", "", text).strip(_PUNCT)
        text = re.sub(r"([,，、])[,，、]+", r"\1", text)
    visual = _compact(text)
    if re.fullmatch(r"(?:查看)?(?:全部|所有)?(?:的?(?:图片|照片|抓拍图片|抓拍))?", visual):
        visual = ""
    result["visual"] = visual
    return result


_HEADERS = {
    "文件名": "filename", "图片名": "filename", "图片文件名": "filename",
    "拍摄时间": "captured_at", "时间": "captured_at", "抓拍时间": "captured_at",
    "摄像头编号": "camera_id", "点位编号": "camera_id", "摄像头ID": "camera_id",
    "摄像头": "camera_name", "点位": "camera_name", "摄像头名称": "camera_name",
    "来源": "metadata_source", "元数据来源": "metadata_source",
}


def parse_csv(raw: bytes) -> dict[str, dict]:
    """Map CSV rows by their original basename; duplicate basenames are ambiguous."""
    if not raw:
        return {}
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise ValueError("请使用 UTF-8 或 GB18030 编码的 CSV 文件") from exc
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        keys = [_HEADERS.get(k.strip(), k.strip().lower()) for k in next(reader, [])]
        if "filename" not in keys:
            raise ValueError("CSV 缺少 filename（文件名）列")
        if len(set(keys)) != len(keys):
            raise ValueError("CSV 表头有重复列")
        rows, seen = {}, set()
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue
            if len(cells) > len(keys):
                raise ValueError(f"CSV 第 {reader.line_num} 行列数超过表头")
            row = dict(zip(keys, (c.strip() for c in cells)))
            name = row["filename"].replace("\\", "/").split("/")[-1] if "filename" in row else ""
            if not name or name in {".", ".."} or "\0" in name:
                raise ValueError(f"CSV 第 {reader.line_num} 行文件名无效")
            if name.casefold() in seen:
                raise ValueError(f"CSV 文件名重复：{name}")
            seen.add(name.casefold())
            rows[name] = row
    except csv.Error as exc:
        raise ValueError(f"CSV 第 {reader.line_num} 行格式有误") from exc
    return rows


_FILE = re.compile(r"^(?:([A-Za-z][A-Za-z0-9_-]*)_)?(\d{8})_(\d{6})(?:[_.-]|$)")


def _timestamp(value: str) -> str:
    value = re.sub(r"^(\d{4})[/:](\d{1,2})[/:](\d{1,2})", r"\1-\2-\3", value).replace("T", " ")
    value = re.sub(r"\.\d+$", "", value)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y%m%d_%H%M%S"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    raise ValueError(f"无效拍摄时间：{value}，请使用 YYYY-MM-DD HH:MM:SS")


def metadata(filename: str, exif_time: str, row: dict, defaults: dict) -> dict:
    """CSV > named file > EXIF > batch defaults. Never infer time from filesystem dates."""
    row, defaults = row or {}, defaults or {}
    file_fields = {}
    if m := _FILE.match(filename):
        # Generic IMG_/DSC_ prefixes and arbitrary file labels are not camera IDs.
        camera = m[1] if m[1] and re.fullmatch(r"cam[-_]?[A-Za-z0-9]+", m[1], re.I) else ""
        file_fields = dict(camera_id=camera, captured_at=f"{m[2]}_{m[3]}")
    result = dict(captured_at="", camera_id="", camera_name="")
    sources = []
    for source, fields in (
        (row.get("metadata_source") or "CSV", row), ("文件名", file_fields),
        ("EXIF", {"captured_at": exif_time}), (defaults.get("metadata_source") or "批量补录", defaults),
    ):
        for key in result:
            value = str(fields.get(key) or "").strip()
            if result[key] or not value:
                continue
            if key == "camera_name" and fields.get("camera_id") and fields["camera_id"] != result["camera_id"]:
                continue
            if key == "camera_id" and result["camera_name"] and fields.get("camera_name") not in (
                None, "", result["camera_name"]
            ):
                continue
            try:
                result[key] = _timestamp(value) if key == "captured_at" else value
            except ValueError:
                # Malformed camera clocks should not make the image unsearchable.
                # Keep explicit CSV fields and manual batch inputs strict.
                if fields is row or fields is defaults:
                    raise
                continue
            if source not in sources:
                sources.append(source)
    result["metadata_source"] = "、".join(sources) or row.get("metadata_source") or ""
    return result
