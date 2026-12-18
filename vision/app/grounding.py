"""Grounding DINO Tiny / ONNX Runtime, local assets only. No network, training or identifiers."""
import base64
import hashlib
import io
import math
from pathlib import Path
import threading
import time

from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / 'models' / 'grounding-dino-tiny'
HASHES = {
    'model.onnx': '70bf2d3310d1ae73769c96a71e00cbf2861eb33a1f4d97d84a108a7bf02c03c9',
    'vocab.txt': '07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3',
}
# Short, concrete nouns. "head" is not face detection/recognition or
# evidence of a covering. "bag" is NOT a claim it contains freight.
PHRASES = (
    ('person','person'), ('head','head'), ('load','box'), ('load','bag')
)
_LOCK = threading.Lock()
_INSTANCE = None


def wordpieces(word, vocab):
    # Greedy WordPiece for our fixed list of lower-case English tokens only.
    ids=[]
    start=0
    while start<len(word):
        for end in range(len(word), start, -1):
            token=('##' if start else '')+word[start:end]
            if token in vocab:
                ids.append(vocab[token])
                start=end
                break
        else:
            raise ValueError("词表与固定检测词不匹配")
    return ids


def prompt_tokens(vocab, phrases):
    ids=[vocab['[CLS]']]
    groups={}
    for label,phrase in phrases:
        start=len(ids)
        for word in phrase.split():
            ids.extend(wordpieces(word,vocab))
        groups.setdefault(label,[]).extend(range(start,len(ids)))
        ids.append(vocab['.'])
    ids.append(vocab['[SEP]'])
    if len(ids)>256:
        raise ValueError('检测词超出长度限制')
    return ids,groups


def iou(a,b):
    w=max(0,min(a[2],b[2])-max(a[0],b[0]))
    h=max(0,min(a[3],b[3])-max(a[1],b[1]))
    area=lambda q:(q[2]-q[0])*(q[3]-q[1])
    return w*h/max(1,area(a)+area(b)-w*h)


def xyxy(row):
    x,y,w,h=map(float,row)
    if not all(map(math.isfinite,(x,y,w,h))):return None
    box=[min(1000,max(0,round(v*1000))) for v in (x-w/2,y-h/2,x+w/2,y+h/2)]
    return box if box[2]-box[0]>4 and box[3]-box[1]>4 else None


class Detector:
    def __init__(self):
        for name,expected in HASHES.items():
            with (ROOT/name).open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=expected:
                    raise ValueError('定位模型或词表校验失败')
        import numpy as np
        import onnxruntime as ort
        ort.disable_telemetry_events()
        self.np=np
        opt=ort.SessionOptions()
        opt.intra_op_num_threads=3
        opt.inter_op_num_threads=1
        opt.enable_mem_pattern=False
        opt.enable_cpu_mem_arena=False
        opt.add_session_config_entry('session.intra_op.allow_spinning','0')
        opt.log_severity_level=3
        self.session=ort.InferenceSession(str(ROOT/'model.onnx'),sess_options=opt,providers=['CPUExecutionProvider'])
        self.vocab={w:i for i,w in enumerate((ROOT/'vocab.txt').read_text('utf-8').splitlines())}
        self.valid_inputs={x.name for x in self.session.get_inputs()}
        if self.valid_inputs!={'pixel_values','pixel_mask','input_ids','token_type_ids','attention_mask'}:
            raise ValueError('定位模型输入接口不兼容')
        self.mean=np.array([.485,.456,.406],dtype=np.float32)
        self.std=np.array([.229,.224,.225],dtype=np.float32)

    def detect(self,image,phrases=PHRASES,minimum=.12):
        np=self.np
        ids,groups=prompt_tokens(self.vocab,phrases)
        tokens=np.asarray([ids],dtype=np.int64)
        with Image.open(io.BytesIO(base64.b64decode(image.split(',',1)[1]))) as src:
            pixels=src.convert('RGB').resize((800,800),Image.Resampling.BILINEAR)
        rgb=np.asarray(pixels,dtype=np.float32)
        rgb/=255
        rgb-=self.mean
        rgb/=self.std
        inputs=dict(pixel_values=np.ascontiguousarray(rgb.transpose(2,0,1)[None]),
                    pixel_mask=np.ones((1,800,800),dtype=np.int64),
                    input_ids=tokens,token_type_ids=np.zeros_like(tokens),attention_mask=np.ones_like(tokens))
        logits,boxes=self.session.run(['logits','pred_boxes'],inputs)
        if logits.shape[:2]!=(1,900) or boxes.shape!=(1,900,4) or not np.isfinite(boxes).all(axis=2).any():
            raise ValueError('定位模型输出无效')
        # The padding logits may be -inf. Only the tokens of object nouns
        # contribute to scores. Suppress repeat proposals per category.
        out=[]
        for label,columns in groups.items():
            raw=np.max(logits[0][:,columns],axis=1)
            finite=np.isfinite(raw)
            if not finite.any():raise ValueError('定位得分无效')
            raw=np.where(finite,raw,-60.)
            scores=1/(1+np.exp(-np.clip(raw,-60,60)))
            accepted=[]
            for j in np.argsort(-scores):
                score=float(scores[j])
                if score<minimum or len(accepted)>=8:break
                box=xyxy(boxes[0,j])
                if not box or any(iou(box,q)>.48 for q in accepted):continue
                accepted.append(box)
                out.append(dict(label=label,box=box,score=round(score,5)))
        return out


def get():
    global _INSTANCE
    with _LOCK:
        if _INSTANCE is None:
            _INSTANCE=Detector()
        return _INSTANCE


def loaded():
    return _INSTANCE is not None


def detect(image):
    try:
        d=get()
        try:
            return d.detect(image)
        except Exception as exc:
            # Transient OS allocations can fail under load. At most one retry.
            print('Local detector: retry',type(exc).__name__,flush=True)
            time.sleep(.35)
            return d.detect(image)
    except Exception as exc:
        print('Local detector: stopped',type(exc).__name__,flush=True)
        raise RuntimeError('定位模型未完成推理，请核对模型、词表和可用内存；未按单模型输出结论。') from exc

