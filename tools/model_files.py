"""Verify the offline models. Only the explicit --download option uses the network."""
import argparse
from hashlib import file_digest
from pathlib import Path
import sys
from urllib.request import urlopen
from shutil import copyfileobj

ROOT = Path(__file__).resolve().parents[1] / "models"
SNAPSHOTS = {
    "siglip2": ("google/siglip2-base-patch16-224", "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"),
    "rtdetr": ("PekingU/rtdetr_r18vd", "ac77a11ff0170a41b771c03264987f8ce2b0d753"),
    "blip": ("Salesforce/blip-itm-base-coco", "bed8ad38cb2d04a5a4bdf2d071b3c3c0a4aa724c"),
}
SHA256 = {
    "siglip2/config.json": "fe8b5fe6d5734360678fd71c11c21e1ea3364bd8598d34295d9206335973ffd7",
    "siglip2/model.safetensors": "612923381c76ec5a9bed335d1c48827e3f2e506ac31b044b63b2031fadee6a0b",
    "siglip2/preprocessor_config.json": "9b36b57ebaf20f09bf4c22100ccc21877ea6bfe5aead0c00c59f8af8ccefacfc",
    "siglip2/special_tokens_map.json": "baec30ea10906f16adb8c18af7a34023002c1746542612b8b41c9f09e1351351",
    "siglip2/tokenizer_config.json": "14afe629fe4959b9e0d51e1852b8d9f7ad074f90a1a7125a4fcdd17f06e78fc8",
    "siglip2/tokenizer.json": "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322",
    "siglip2/tokenizer.model": "61a7b147390c64585d6c3543dd6fc636906c9af3865a5548f27f31aee1d4c8e2",
    "siglip2/README.md": "39ac3705d62af9ffa1a14675b8ccb220a75f2d81acd530e564a3b1e3dfe418d8",
    "rtdetr/config.json": "8493be71f51a1c0a741f8f71ec151039227579379de7bcba047c0470d9320c3c",
    "rtdetr/model.safetensors": "fe87a5a30f5daf298d10794c7682a63b6107986f97d6a770ba948d89e4340093",
    "rtdetr/preprocessor_config.json": "ffb4b9461a1dad746be8f0f9c8330ed7743a1ba5fba4f75c232cd281b3d4c64a",
    "rtdetr/README.md": "0d6d6065595011f4897e724f11d2b86494764eba68e3514cc6c70f0a851e539e",
    "blip/config.json": "3e6464c2ce7c54512ddb101c5e9a8e77f4c2d637be9e3d005667ccd4a34c6ef2",
    "blip/preprocessor_config.json": "0aa66e2e9ac3ea3b5cd4388c35072e22db4e1cc1f96c7872bed07749c712ade1",
    "blip/pytorch_model.bin": "017fb3e7f4e125f13a8a4717f1402dbe0d0bb877474b4a203db13a4447b0227f",
    "blip/README.md": "db2e7ff1e647bc42d8b0d4cd3653ad65c1d24b5559a153e6e6ea2f3c12edd978",
    "blip/special_tokens_map.json": "b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3",
    "blip/tokenizer_config.json": "86da6fdb761b02f73a05561aba71711c2d7c205fe1fd1744046173a410263925",
    "blip/tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "blip/vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}


def matches(path, expected):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest() == expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="restore missing/corrupt model files")
    parser.add_argument("--mirror", action="store_true", help="use hf-mirror.com with --download")
    args = parser.parse_args()
    endpoint = "https://hf-mirror.com" if args.mirror else "https://huggingface.co"
    missing = 0
    for name, digest in SHA256.items():
        target = ROOT / name
        if matches(target, digest):
            print("OK", name)
            continue
        if not args.download:
            print("MISSING OR MISMATCH", name)
            missing += 1
            continue
        folder, filename = name.split("/")
        repo, rev = SNAPSHOTS[folder]
        target.parent.mkdir(exist_ok=True, parents=True)
        temp = target.with_name(filename + ".download")
        print("GET", name, flush=True)
        url = f"{endpoint}/{repo}/resolve/{rev}/{filename}"
        with urlopen(url, timeout=90) as source, temp.open("wb") as destination:
            copyfileobj(source, destination, length=1024**2)
        if not matches(temp, digest):
            raise RuntimeError(f"SHA256 mismatch: {name}")
        temp.replace(target)
        print("OK", name)
    return int(missing > 0)


if __name__ == "__main__":
    sys.exit(main())
