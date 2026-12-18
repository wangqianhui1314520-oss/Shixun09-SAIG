"""Offline, image-level text search using SigLIP 2 + within-picture RT-DETR crops.

A row always denotes a full image or one temporary region of that image. There
is no mapping of people between pictures. Scores are for ordering, not odds.
"""
from __future__ import annotations

import os
from collections import OrderedDict
from .verifier import Verifier
from pathlib import Path
import re
import threading

import numpy as np
from PIL import Image

VERSION = "siglip2b224-rtdetr18-v1"
DIM = 768
_MODELS = Path(__file__).resolve().parents[1] / "models"
_LOCK = threading.RLock()
_runtime = None
_verifier = None
_rank_cache = OrderedDict()


def device_name() -> str:
    """Return a concise display label, without loading models."""
    if _runtime is not None:
        return _runtime.label
    if os.environ.get("SHIXUN_DEVICE", "").lower() == "cpu":
        return "CPU"
    import torch
    return f"CUDA · {torch.cuda.get_device_name(0)}" if torch.cuda.is_available() else "CPU"


def load() -> None:
    """Load a single inference instance from the two pinned local model folders."""
    global _runtime
    with _LOCK:
        if _runtime is not None:
            return
        for folder in ("siglip2", "rtdetr"):
            if not (_MODELS / folder / "model.safetensors").is_file():
                raise RuntimeError(f"缺少 {folder} 权重，请运行环境自检。")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        os.environ["TOKENIZERS_PARALLELISM"] = "false"
        _runtime = _Inference()


class _Inference:
    def __init__(self):
        import torch
        from transformers import (
            AutoTokenizer, RTDetrForObjectDetection, RTDetrImageProcessor, SiglipModel, SiglipImageProcessor,
        )
        self.torch = torch
        self.label = device_name()
        self.device = "cpu" if self.label == "CPU" else "cuda"
        # A bounded pool also leaves CPU capacity available for the web app.
        torch.set_num_threads(min(6, torch.get_num_threads()))
        self.dtype = torch.float32 if self.device == "cpu" else torch.float16
        options = dict(local_files_only=True, use_safetensors=True)
        sig, rt = _MODELS / "siglip2", _MODELS / "rtdetr"
        self.tokenizer = AutoTokenizer.from_pretrained(sig, local_files_only=True)
        self.image_proc = SiglipImageProcessor.from_pretrained(sig, local_files_only=True)
        self.det_proc = RTDetrImageProcessor.from_pretrained(rt, local_files_only=True)
        self.sig = SiglipModel.from_pretrained(sig, dtype=self.dtype, **options).eval().to(self.device)
        self.det = RTDetrForObjectDetection.from_pretrained(rt, **options).eval().to(self.device)
        self._object_cache = OrderedDict()

    def counts(self, path):
        """Count visible instances on an already short-listed thumbnail, not in the whole library."""
        if path not in self._object_cache:
            with Image.open(path) as im:
                small = im.convert("RGB").resize((640, 640), Image.Resampling.BILINEAR)
            with self.torch.inference_mode():
                inputs = self.det_proc(images=small, do_resize=False, return_tensors="pt").to(self.device)
                det = self.det_proc.post_process_object_detection(self.det(**inputs), threshold=.42)[0]
                labels = (self.det.config.id2label[x] for x in det["labels"].tolist())
                self._object_cache[path] = _distinct_counts(zip(labels, det["boxes"].clamp(0,1).tolist()))
            if len(self._object_cache) > 128:
                self._object_cache.popitem(last=False)
        self._object_cache.move_to_end(path)
        return self._object_cache[path]

    def _array(self, features):
        return self.torch.nn.functional.normalize(features.float(), dim=-1).cpu().numpy()

    def encode_text(self, prompts):
        with self.torch.inference_mode():
            inputs = self.tokenizer(
                prompts, padding="max_length", max_length=64, truncation=True, return_tensors="pt"
            )
            return self._array(self.sig.get_text_features(**inputs.to(self.device)))

    def encode_image(self, image):
        # PIL RGB resize in advance avoids an extra full-resolution NumPy copy.
        rgb = image.convert("RGB") if image.mode != "RGB" else image
        small = rgb.resize((640, 640), Image.Resampling.BILINEAR)
        with self.torch.inference_mode():
            inputs = self.det_proc(images=small, do_resize=False, return_tensors="pt").to(self.device)
            detected = self.det_proc.post_process_object_detection(self.det(**inputs), threshold=0.40)[0]
            mask = detected["labels"] == self.det.config.label2id["person"]
            people = detected["boxes"][mask].clamp(0, 1).cpu().tolist()
            boxes = [None]
            crops = [rgb.resize((224, 224), Image.Resampling.BILINEAR)]
            for x1, y1, x2, y2 in people:
                w, h = x2 - x1, y2 - y1
                if w * h < 0.003 or w * rgb.width < 12 or h * rgb.height < 24:
                    continue
                # A little room around the torso keeps bags and other carried objects.
                extent = (max(0, x1-.15*w), max(0, y1-.08*h), min(1, x2+.15*w), min(1, y2+.04*h))
                rect = tuple(round(v * scale) for v, scale in zip(extent, rgb.size * 2))
                crops.append(rgb.resize((224, 224), Image.Resampling.BILINEAR, box=rect))
                boxes.append([x1, y1, x2, y2])
                if len(crops) >= 9:  # bound both latency and temporary GPU allocations
                    break
            pixels = self.image_proc(images=crops, do_resize=False, return_tensors="pt").pixel_values
            features = self.sig.get_image_features(pixel_values=pixels.to(self.device, self.dtype))
            return self._array(features), boxes


def encode_image(image: Image.Image) -> tuple[np.ndarray, list]:
    """Image must already have EXIF orientation applied. First box is None."""
    with _LOCK:
        load()
        return _runtime.encode_image(image)


# Local prompt expansion, *not* labels for pictures. Unknown wording is always
# kept in the original Chinese prompt. Never use names, filenames or metadata.
_COLORS = {
    "红": "red", "白": "white", "黑": "black", "绿": "green", "黄": "yellow",
    "金": "gold", "青": "cyan", "紫": "purple", "蓝": "blue", "灰": "gray", "粉": "pink", "橙": "orange",
    "橘": "orange", "棕": "brown", "褐": "brown", "银": "silver", "米": "beige",
    "粉红": "pink", "天蓝": "sky blue", "藏青": "navy blue", "卡其": "khaki",
    "深蓝": "dark blue", "浅蓝": "light blue", "橘黄": "orange", "米白": "cream",
}
_WEAR = {
    "针织帽": "knit cap", "有檐帽": "baseball cap", "鸭舌帽子": "baseball cap",
    "安全帽": "hard hat", "鸭舌帽": "baseball cap", "遮阳帽": "sun hat",
    "太阳镜": "sunglasses", "墨镜": "sunglasses", "眼镜": "glasses", "口罩": "face mask",
    "西装": "suit", "西服": "suit", "短袖衫": "t-shirt", "冲锋衣": "jacket",
    "背心": "tank top", "连帽衫": "hoodie", "短袖t恤": "t-shirt",
    "外套": "jacket", "夹克": "jacket", "夹克衫": "jacket", "外衣": "jacket",
    "衬衣": "shirt", "衬衫": "shirt", "大衣": "coat", "雨衣": "raincoat",
    "风衣": "trench coat", "上衣": "top", "衣服": "top", "短袖": "t-shirt",
    "羽绒服": "puffer jacket", "长袖": "long-sleeved shirt", "t恤": "t-shirt",
    "毛衣": "sweater", "运动服": "tracksuit", "卫衣": "hoodie", "马甲": "vest",
    "连衣裙": "dress", "裙子": "skirt", "短裙": "skirt", "长裙": "long skirt",
    "背带裤": "overalls", "背带牛仔裤": "denim overalls", "连体裤": "jumpsuit", "背带裙": "pinafore dress",
    "短裤": "shorts", "裤子": "pants", "牛仔裤": "jeans", "长裤": "pants",
    "帽子": "hat", "棒球帽": "baseball cap", "头盔": "helmet", "围巾": "scarf",
    "鞋子": "shoes", "运动鞋": "sneakers", "双肩包": "backpack", "背包": "backpack",
    "书包": "backpack", "单肩包": "shoulder bag", "斜挎包": "crossbody bag",
}
_CARRY = {
    "手袋": "handbag", "箱子": "suitcase", "旅行箱": "suitcase",
    "纸盒": "cardboard box", "纸箱子": "cardboard box", "包裹": "parcel",
    "文件夹": "folder", "扇子": "fan", "圆扇": "round fan", "水壶": "water bottle",
    "塑料袋": "plastic bag", "纸箱": "cardboard box", "鲜花": "bouquet", "相机": "camera",
    "咖啡": "coffee cup", "咖啡杯": "coffee cup", "纸杯": "paper cup", "外带杯": "takeaway cup",
    "矿泉水": "water bottle", "气球": "balloon", "面包": "loaf of bread",
    "长面包": "baguette", "法棍": "baguette", "法棍面包": "baguette", "长棍面包": "baguette",
    "公文包": "briefcase", "手提包": "handbag", "提包": "handbag",
    "帆布袋": "canvas bag", "袋子": "bag", "遮阳伞": "umbrella", "太阳伞": "umbrella",
    "纸袋": "paper bag", "购物袋": "shopping bag", "手提袋": "tote bag",
    "雨伞": "umbrella", "行李箱": "suitcase", "拉杆箱": "suitcase",
    "行李": "luggage", "手机": "cell phone", "水瓶": "water bottle",
}
_SMALL = {"帽":"hat", "衣":"shirt", "裤":"pants", "包":"bag", "伞":"umbrella", "鞋":"shoes", "裙":"skirt"}
_NEGATION = re.compile(r"没有|不是|不要|排除|但不|并非|[没不未](?:有)?(?:拿|骑|推|穿|戴|背|打|撑|带|提|牵|遮|抱)|除了|无帽|无伞|无背包")
_ITEMS = _WEAR | _CARRY | _SMALL
_TEXTURES = {"条纹":"striped", "横纹":"striped", "竖纹":"striped", "格子":"plaid",
             "格纹":"plaid", "碎花":"floral", "波点":"polka dot", "迷彩":"camouflage"}
_COLOR = "|".join(sorted(_COLORS, key=len, reverse=True))
_PATTERN = re.compile(
    rf"(?:({_COLOR})(?:色的?|的)?(?:和|与)?(?:({_COLOR})(?:色的?|的)?(?:相间的?)?)?)?"
    "(?:(" + "|".join(sorted(_TEXTURES, key=len, reverse=True)) + ")的?)?"
    "(" + "|".join(sorted(_ITEMS, key=len, reverse=True)) + ")"
)


PUSH = "walking next to a bicycle and pushing it by hand"
RIDE = "riding a bicycle"


def negative_query(text):
    return bool(_NEGATION.search(text))


_OBJECTS = {"小狗":"dog","狗":"dog","犬":"dog","柯基":"dog","金毛":"dog","柴犬":"dog","拉布拉多":"dog",
            "哈士奇":"dog","泰迪犬":"dog","牧羊犬":"dog","小猫":"cat","猫":"cat","雨伞":"umbrella","伞":"umbrella",
            "行李箱":"suitcase","拉杆箱":"suitcase","自行车":"bicycle","单车":"bicycle","汽车":"car"}
_NUMS = dict(zip("一二两三四五六七八九十", (1,2,2,3,4,5,6,7,8,9,10)))
_COUNT = re.compile(r"(?<![0-9一二两三四五六七八九十])([1-9]\d?|[一二两三四五六七八九十])(?:只|条|辆|把|个|台)"
                    rf"(?:{_COLOR})?(?:色的?|的)?("+"|".join(_OBJECTS)+")")


def _count_conditions(text):
    """Explicit count of visible objects, never a count of identities or of owners."""
    return [(_OBJECTS[noun], int(n) if n.isdigit() else _NUMS[n])
            for n, noun in _COUNT.findall(re.sub(r"\s+","",text))]


def review_note(text):
    if negative_query(text):
        return "排除条件未自动核验，以下仅为检索线索，请人工确认。"
    notes = []
    if _count_conditions(text):
        notes.append("数量按整图可见物件估计，遮挡和归属需复核")
    if "咖啡" in text:
        notes.append("仅匹配杯子外观，饮品内容需复核")
    return "；".join(notes)


def _scene_caption(text):
    """A parked object is evidence about the scene, not about a person in a crop."""
    if not re.search("停着|停放|停在|停靠|停了|停有|停好", text) or re.search("骑|推|牵|穿|戴|背着|手持|站在|拿着", text):
        return ""
    m = re.search(rf"(?:({_COLOR})(?:色的?|的)?)?(自行车|单车|摩托车|汽车|轿车)",text)
    if not m:
        return ""
    noun = {"自行车":"bicycle","单车":"bicycle","摩托车":"motorcycle","汽车":"car","轿车":"car"}[m[2]]
    scene = "a parked " + (_COLORS[m[1]]+" " if m[1] else "") + noun
    if re.search("长椅|长凳",text):
        scene += " next to a bench"
    if re.search("海边|海滩|沙滩",text):
        scene += " by the sea"
    return scene


def _attributes(text: str) -> list[str]:
    if negative_query(text):
        return []
    attributes = []
    text = re.sub(r"\s+", "", text.lower().replace("Ｔ", "t").replace("ｔ", "t").replace("t恤衫", "t恤"))
    text = re.sub(r"(双肩背包|双肩书包)", "双肩包", text)
    bagged_bread = re.search(r"(?:袋|包)(?:装的?|的)?(?:长棍?|法棍)?面包|袋法棍",text)
    if bagged_bread:
        # Match compound nouns before falling back to individual characters, e.g. 包.
        attributes.append("carrying a bag of bread")
        text = text[:bagged_bread.start()] + text[bagged_bread.end():]
    text = re.sub(r"背(?:着|了)?(?:一?[只个])?([黑蓝绿红灰白橙黄紫粉棕]{0,2}色?的?)包", r"\1双肩包", text)
    text = re.sub(r"([黑蓝绿红灰白橙黄紫粉棕])色?的?衣服", r"\1色上衣", text)
    # Normalize postposed colours before building auxiliary English clauses.
    text = re.sub(r"("+"|".join(sorted(_ITEMS,key=len,reverse=True))+
                  r")(?:是|为|呈)(" + _COLOR + r")色的?",r"\2色\1",text)
    for color, other, texture, item in _PATTERN.findall(text):
        if not color and not texture and item in _SMALL and item not in ("伞", "包", "帽"):
            continue
        if _ITEMS[item] == "suitcase":
            action = "pulling"
        elif _ITEMS[item] in ("umbrella", "coffee cup", "takeaway cup", "paper cup", "loaf of bread", "baguette"):
            action = "holding"
        elif item in _CARRY or item == "包" or _ITEMS[item] == "backpack":
            action = "carrying"
        else:
            action = "wearing"
        colors = " and ".join(_COLORS[c] for c in (color,other) if c)
        noun = " ".join(filter(None, [colors, _TEXTURES.get(texture), _ITEMS[item]]))
        article = "" if _ITEMS[item] in {"overalls", "denim overalls", "pants", "jeans", "shorts", "shoes", "sneakers", "luggage", "sunglasses", "glasses"} else (
            "an " if noun[0] in "aeiou" else "a "
        )
        attributes.append(f"{action} {article}{noun}")
    if re.search("手推车|小推车|平板车|推货车|购物车",text):
        attributes.append("pushing a cart")
    elif re.search(r"推(?:着)?(?:一辆)?(?:自行车|单车|车)", text) and not re.search("婴儿车|童车|手推车", text):
        attributes.append(PUSH)
    elif re.search(r"骑(?:着)?(?:一辆)?(?:自行车|单车|车)", text):
        attributes.append(RIDE)
    elif re.search(r"自行车|单车", text):
        attributes.append("with a bicycle")
    if re.search(r"推(?:着)?(?:一辆)?(?:童车|婴儿车)", text):
        attributes.append("pushing a stroller")
    if re.search(r"跑步|奔跑|慢跑|跑着|跑动", text):
        attributes.append("running")
    reading = re.search(r"看书|读书|阅读(?:书籍|一本书|书本|图书)?(?!报纸|手机|文件|杂志)|翻书",text)
    seated = bool(re.search("坐在|坐着|坐于|(?:长椅|长凳)上",text))
    if reading:
        prefix = ("sitting on a bench and " if re.search("长凳|长椅", text) else "sitting and ") if seated else ""
        attributes.append(prefix+"reading a book")
    elif seated:
        attributes.append("sitting down")
    for pattern, phrase in [
        ("骑马", "riding a horse"), (r"(?:遛|牵着?)(?:[一二两三四五六七八九十\d]+[条只])?小?狗", "walking a dog"),
        ("骑.*摩托", "riding a motorcycle"), ("骑.*电动", "riding a scooter"),
        ("打电话|接电话", "talking on the phone"),
        ("滑板", "riding a skateboard"), ("蹲下|蹲着", "squatting"),
    ]:
        if re.search(pattern, text):
            if phrase == "walking a dog" and any(k == "dog" and n > 1 for k,n in _count_conditions(text)):
                phrase = "walking dogs"
            attributes.append(phrase)
    if re.search("花店|鲜花店|花摊",text):
        attributes.append("near a flower shop")
    return list(dict.fromkeys(attributes))[:5]


def _captions(parts):
    if not parts:
        return []
    prompts = ["a person " + " and ".join(parts)]
    if len(parts) > 1:
        prompts.extend("a person " + clause for clause in parts)
    # The inverse action is often the closest visual neighbour.
    if PUSH in parts or RIDE in parts:
        prompts.append("a person " + (RIDE if PUSH in parts else PUSH))
    return prompts


def _area(box):
    x, y, x2, y2 = box
    return (x2-x) * (y2-y)


def _distinct_counts(pairs):
    groups = {}
    for label, b in pairs:
        if label not in _OBJECTS.values() or _area(b) <= 0:
            continue
        same = groups.setdefault(label, [])
        for a in same:
            inter = max(0,min(a[2],b[2])-max(a[0],b[0])) * max(0,min(a[3],b[3])-max(a[1],b[1]))
            if inter > .65 * (_area(a) + _area(b) - inter):
                break
        else:
            same.append(b)
    return {k:len(v) for k,v in groups.items()}


def _crop(box, wide):
    x, y, x2, y2 = box
    w, h = x2-x, y2-y
    pad = .35 if wide else .05
    return (max(0., x-pad*w), max(0., y-(.55 if wide else .07)*h),
            min(1., x2+pad*w), min(1., y2+.04*h))


def _shortlist(sim, offsets, boxes, paths, attributes):
    # Keep the clauses together: a red coat on one person and a bag on another
    # must not be combined into one high-scoring row.
    score = sim[:, 0]
    if attributes:
        score = .45*score + .55*sim[:, 1]
        if len(attributes) > 1:
            parts = sim[:, 2:2+len(attributes)]
            score = .72*score + .14*parts.mean(1) + .14*parts.min(1)
    wide = any(a.startswith(("pulling", "holding", "riding", "walking", "pushing")) for a in attributes)
    candidates = []
    for i, (start, stop) in enumerate(zip(offsets, offsets[1:])):
        areas = [_area(b) for b in boxes[i][1:]]
        main = [k for k, area in enumerate(areas, 1) if area >= max(areas)*.22]
        if not main or not attributes:
            # Tiny, blurred background people otherwise outscore many full images.
            indices = [0] if not main else [0] + main
            k = max(indices, key=lambda j: score[start+j])
            candidates.append((float(score[start+k]), i, 0, (paths[i], None), sim[start+k, 0]))
            continue
        # Single foreground subject: retain the scene (handles, wheels, etc.).
        # Several prominent subjects: verify each selected region separately.
        for k in sorted(main, key=lambda j: score[start+j], reverse=True)[:2]:
            multiple = len(main) > 1
            region = _crop(boxes[i][k], wide) if multiple else None
            weight = .84 if multiple else (.38 if wide else .58)
            combined = weight*score[start+k] + (1-weight)*score[start]
            zh = weight*sim[start+k, 0] + (1-weight)*sim[start, 0]
            candidates.append((float(combined), i, k, (paths[i], region), float(zh)))
    return sorted(candidates, key=lambda item: item[0], reverse=True)


_PALETTE = ("red", "blue", "black", "white", "green", "yellow", "orange", "purple", "pink", "gray", "silver", "brown")
_COLOR_WORD = re.compile(r"\b(" + "|".join(_PALETTE) + r")\b")


def _color_check(verifier, views, caption, margins, shortlist):
    """For uncertain single items, test competing colors on the very same view."""
    match = _COLOR_WORD.search(caption)
    if not match or len(_COLOR_WORD.findall(caption)) > 1:
        return {}
    # Shared visual tokens keep the extra text-only passes relatively cheap.
    indices = [j for j, m in enumerate(margins) if -1.6 <= m <= 1.2 and shortlist[j][0] >= .10][:4]
    if not indices:
        return {}
    color = match.group()
    alternatives = ("black", "white", "gray", "silver", "brown") if color in (
        "black", "white", "gray", "silver", "brown"
    ) else ("blue", "red", "green", "yellow", "orange", "purple", "pink")
    prompts = []
    for other in alternatives:
        if other == color:
            continue
        alternative = _COLOR_WORD.sub(other, caption, count=1)
        alternative = re.sub(r"\ban? " + other + r"\b", ("an " if other == "orange" else "a ") + other, alternative)
        prompts.append(alternative)
    competing = verifier.compare([views[j] for j in indices], prompts)
    return {j: float(margins[j]-max(r)) for j, r in zip(indices, competing)}


def _generic_tops(parts):
    return [p.endswith((" top", " shirt")) and "long-sleeved" not in p and "tank top" not in p for p in parts]


def _rank(query, matrix, offsets, boxes, paths):
    global _verifier
    negative = negative_query(query)
    scene = "" if negative else _scene_caption(query)
    parts = [scene] if scene else _attributes(query)
    captions = [scene] if scene else _captions(parts)
    prompts = [query] + captions
    if negative:
        # Never assert absence. Use an explicit positive prefix only to sort the manual queue.
        positive = _NEGATION.split(query, maxsplit=1)[0].strip(" ，,、但且的")
        if len(positive)>=3:
            prompts.append(positive)
    sim = matrix @ _runtime.encode_text(prompts).T
    if negative and len(prompts)>1:
        sim[:,0] = .3*sim[:,0]+.7*sim[:,1]
    # Parked vehicles are evaluated on the full scene even if there are bystanders.
    ordered = _shortlist(sim, offsets, [[None] for _ in paths] if scene else boxes, paths, parts)
    results = [None] * len(paths)
    for score, i, k, view, zh in ordered:
        if results[i] is None:
            # No English expansion: rely on the original multilingual signal.
            ok = not parts and not negative and score >= .115
            results[i] = (score, 0, ok)
    if not parts:
        return results

    return confirm(query, parts, captions, ordered, results)


def confirm(query, parts, captions, ordered, results, limit=12):
    """BLIP evidence on a bounded shortlist. The caller owns the result list."""
    global _verifier
    shortlist = [c for c in ordered if c[0] >= .072][:limit]
    if not shortlist:
        return results
    if _verifier is None:
        _verifier = Verifier(_MODELS/"blip", _runtime)
    views = [c[3] for c in shortlist]
    generic = _generic_tops(parts)
    # “衣服/上衣/白衣” may refer to a shirt, a sweater or a jacket. Do not
    # broaden an explicit 衬衫 or 衬衣 request into another kind of garment.
    if any(generic) and not re.search("衬衫|衬衣", query):
        variants = [_captions([p.rsplit(" ",1)[0]+" "+kind if top else p
                               for top,p in zip(generic, parts)]) for kind in ("shirt","top","jacket")]
        combined = _verifier.compare(views, [v[0] for v in variants])
        best = combined.argmax(axis=1)
        joint = combined.max(axis=1)
    else:
        variants = None
        joint = _verifier.compare(views, captions[:1])[:, 0]
    plausible = [j for j, margin in enumerate(joint) if margin >= -.5]
    if len(captions) > 1 and plausible:
        individual = {}
        groups = {}
        for j in plausible:
            prompts = variants[best[j]] if variants else captions
            groups.setdefault(tuple(prompts[1:]), []).append(j)
        for clauses, indices in groups.items():
            checks = _verifier.compare([views[j] for j in indices], clauses)
            individual.update(zip(indices, checks))
    else:
        individual = {}
    color_gap = {}
    if len(parts)==1:
        for v, prompts in enumerate(variants or [captions]):
            subset = [j for j in range(len(views)) if not variants or best[j] == v]
            gap = _color_check(_verifier, [views[j] for j in subset], prompts[0],
                               joint[subset], [shortlist[j] for j in subset])
            color_gap.update({subset[j]: d for j, d in gap.items()})
    for j, (score, i, k, view, zh) in enumerate(shortlist):
        evidence = float(joint[j])
        # A full description should have affirmative joint evidence. For a
        # borderline single attribute, also require strong independent support
        # from multilingual retrieval or a clear margin over competing colors.
        good = evidence >= .8 and zh >= .065
        if len(parts) == 1:
            good = good or (evidence >= 0 and score >= .115 and zh >= .085)
        if j in color_gap:
            good = (good and color_gap[j] >= -.35) or (
                evidence >= -1.6 and color_gap[j] >= 1.5 and score >= .115 and zh >= .085
            )
        details = individual.get(j, ())
        if len(details) and len(parts) > 1:
            weakest = min(details[:len(parts)])
            good &= weakest >= -1.5
            # A carried item must have its own support inside this subject's crop.
            # A high score on the other person's clothing is not evidence of ownership.
            if view[1] is not None:
                for part, strength in zip(parts, details):
                    if part.startswith(("carrying ", "holding ", "pulling ")) and strength < 0:
                        good = False
            if good and any(part.endswith(" umbrella") and strength < 0
                            for part, strength in zip(parts, details)):
                good = _runtime.counts(view[0]).get("umbrella",0)>0
            evidence = .65*evidence + .35*weakest
        if len(details) and (PUSH in parts or RIDE in parts):
            action = joint[j] if len(parts)==1 else details[parts.index(PUSH if PUSH in parts else RIDE)]
            delta = action-details[-1]
            good &= delta > 0
            evidence += .55*delta
        reranked = float(score + .006*evidence)
        if good and (not results[i][2] or reranked > results[i][0]):
            results[i] = (reranked, k, True)
    return results


def _verify_counts(query, paths, results):
    conditions = _count_conditions(query)
    if not conditions or negative_query(query):
        return results
    # Bound inference cost even on a large library. Unchecked images remain weak.
    ordered = sorted((i for i,r in enumerate(results) if r[2]), key=lambda i:-results[i][0])
    for idx,i in enumerate(ordered):
        counts = _runtime.counts(paths[i]) if idx<8 else {}
        if any(counts.get(noun,0)!=n for noun,n in conditions):
            results[i] = (results[i][0],0,False)
    return results


def rank(query, matrix, offsets, boxes, paths, *, hybrid=False):
    """Return (score, local box index, passed) in the original SQL row order."""
    if not paths:
        return []
    if (matrix.ndim != 2 or matrix.shape[1] != DIM or offsets[0] != 0 or
            offsets[-1] != len(matrix) or len(offsets) != len(paths)+1 or
            len(boxes) != len(paths) or any(n <= 0 or n != len(b) for n, b in zip(np.diff(offsets), boxes))):
        raise ValueError("图像索引与模型不兼容，请重新导入此批图片。")
    query = query.strip().lower()
    # Cache only immutable scores, never objects with id, review status or metadata.
    # Paths are content-addressed. Order and layout are part of the key.
    with _LOCK:
        lite = False
        if hybrid:
            from .retrieval import memory_mode, multi_view
            lite = memory_mode()
        key = (query, tuple(paths), tuple(offsets), hybrid, lite)
        if key not in _rank_cache:
            load()
            if hybrid:
                scored = multi_view(query, matrix, offsets, boxes, paths, lite=lite)
            else:
                scored = _rank(query, matrix, offsets, boxes, paths)
            _rank_cache[key] = _verify_counts(query, paths, scored)
        _rank_cache.move_to_end(key)
        while len(_rank_cache) > 24:
            _rank_cache.popitem(last=False)
        return _rank_cache[key]
