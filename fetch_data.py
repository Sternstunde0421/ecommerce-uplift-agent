"""Download and verify the public Hillstrom experiment without overwriting local data."""
import gzip
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import requests


SOURCE = (
    "https://github.com/maks-sh/scikit-uplift-data/releases/download/"
    "hillstrom-v1/hillstorm_no_indices.csv.gz"
)
DEST = Path(__file__).resolve().with_name("hillstrom.csv")
# The release uses LF and decimal amounts. The original CSV uses CRLF
# and omits trailing zeros. Both parsed tables were compared row by row.
RELEASE_HASH = "00a6a868e05a9ffe7382da51629f6d6dce88c5acfc945e79d314ebc78fd3a2c0"
ORIGINAL_HASH = "0e5893329d8b93cefecc571777672028290ab69865718020c78c7284f291aece"


def main():
    if DEST.exists():
        if sha256(DEST.read_bytes()).hexdigest() not in (RELEASE_HASH, ORIGINAL_HASH):
            raise SystemExit("已有 hillstrom.csv 与已验证的两个版本不符。请另行备份并移走后重试。")
        print("已有 hillstrom.csv，校验通过。")
        return

    response = requests.get(SOURCE, timeout=(10, 60))
    response.raise_for_status()
    with gzip.GzipFile(fileobj=BytesIO(response.content)) as archive:
        data = archive.read(5_000_000)
    if sha256(data).hexdigest() != RELEASE_HASH:
        raise SystemExit("下载文件未通过 SHA-256 校验，未写入数据。")
    with DEST.open("xb") as target:
        target.write(data)
    print("已下载并校验 hillstrom.csv（64,000 行）。")


if __name__ == "__main__":
    main()
