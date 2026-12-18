"""Fuse scene, local and bilingual similarity. Never use file names or batch labels."""
from __future__ import annotations

import gc
import logging
import os
import re

from . import engine as e
from .vision_review import enough_commit

log = logging.getLogger("uvicorn.error")
# Operating points for the pinned SigLIP2 checkpoint, not probabilities.
MIN_OPEN = .112
MIN_LOCAL = .105
NEAR_BEST = .030
BLIP_VIEWS = 5


def memory_mode():
    """Called under the inference lock. Preserve headroom for the native CPU backend."""
    forced = os.environ.get("SHIXUN_LOW_MEMORY") == "1"
    if e._verifier is not None and (forced or not enough_commit(1.0)):
        e._verifier = None
        gc.collect()
        log.warning("已释放附加图文模型，保留整图与局部检索。")
        return True
    return forced or (e._verifier is None and not enough_commit(2.4))


def _confirm(query, parts, captions, ordered, count):
    blank = [(0., 0, False)] * count
    if not parts or not ordered or ordered[0][0] < .083:
        return blank
    try:
        return e.confirm(query, parts, captions, ordered, blank.copy(), limit=BLIP_VIEWS)
    except (RuntimeError, MemoryError, OSError, ValueError) as err:
        # Optional evidence should not make indexed images inaccessible.
        log.warning("图文核验未完成，保留语义排序：%s", type(err).__name__)
        return blank


def multi_view(query, matrix, offsets, boxes, paths, *, lite=False):
    negative = e.negative_query(query)
    anchor = e._NEGATION.split(query, 1)[0].strip(" ，,、但且的") if negative else query
    anchored = not negative or (len(anchor) >= 3 and bool(e._attributes(anchor)))
    text = anchor if anchored else query
    scene = e._scene_caption(text)
    parts = [scene] if scene else e._attributes(text)
    captions = [scene] if scene else e._captions(parts)
    prompts = [text] + captions
    if negative and anchored:
        prompts.append(query)
    sim = matrix @ e._runtime.encode_text(prompts).T
    if negative and anchored:
        sim[:, 0] = .82 * sim[:, 0] + .18 * sim[:, -1]
    regions = [[None] for _ in paths] if scene else boxes
    ordered = e._shortlist(sim, offsets, regions, paths, parts)
    verified = (_confirm(text, parts, captions, ordered, len(paths))
                if anchored and not lite else [(0., 0, False)] * len(paths))
    # A small object, or a relation involving multiple subjects, may only be
    # visible in the full frame. Do not force "a person carrying ..." on it.
    context = bool(scene or re.search(
        r"两人|两个人|多人|并排|一群|前面|后面|旁边|左边|右边|停在|摆在|放在|堆着|摆放|排列", text))
    best = {}
    for row in ordered:
        best.setdefault(row[1], row)
    whole = [float(sim[start, 0]) for start in offsets[:-1]]
    top_scene, top_local = max(whole), ordered[0][0]
    results = []
    for i, full in enumerate(whole):
        joint, _, k, _, zh = best[i]
        start, stop = offsets[i:i+2]
        # This signal affects ranking only. It does not join attributes taken
        # from different people or designate any specific person in the scene.
        local = float(max(sim[start:stop, 0]))
        combined = (.62 * full + .28 * joint + .10 * local if context else
                    .34 * full + .48 * joint + .18 * local)
        grade, region = False, 0
        if anchored:
            checked, box, ok = verified[i]
            close = joint >= top_local - NEAR_BEST
            supports_scene = full >= top_scene - .018
            if ok and not negative:
                combined = .63 * combined + .37 * checked + .008
                grade, region = True, box
            elif not parts:
                if joint >= MIN_OPEN and (close or supports_scene):
                    grade = "ranked"
            elif context and supports_scene and full >= MIN_OPEN:
                grade = "ranked"
            elif close and joint >= MIN_LOCAL:
                english = float(max(sim[start, 1], sim[start+k, 1]))
                # A rejected colour combination needs support in both languages.
                # Never treat a positive prefix as proof of an exclusion.
                compound = len(e._COLOR_WORD.findall(captions[0])) >= 2
                if ((ok and negative) or
                    (joint >= .134 and zh >= .123 and english >= .15 and
                     (not compound or full >= .14)) or
                    (not compound and max(zh, full) >= .125 and english >= .123) or
                    (not compound and zh >= .114 and english >= .151)):
                    grade = "ranked"
        results.append((float(combined), region, grade))
    return results
