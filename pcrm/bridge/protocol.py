"""Native Messaging 메시지 형식: 4바이트 길이(시스템 바이트 순서) + UTF-8 JSON (과제 3 2.4.4)."""
from __future__ import annotations

import json
import struct
from typing import BinaryIO

MAX_TO_BROWSER = 1024 * 1024  # 호스트 → 브라우저 메시지 최대 1MB


def read_msg(stream: BinaryIO) -> dict | None:
    raw = stream.read(4)
    if len(raw) < 4:
        return None
    (n,) = struct.unpack("=I", raw)
    body = stream.read(n)
    if len(body) < n:
        return None
    return json.loads(body.decode("utf-8"))


def write_msg(stream: BinaryIO, msg: dict) -> None:
    data = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_TO_BROWSER:
        raise ValueError("message too large")
    stream.write(struct.pack("=I", len(data)) + data)
    stream.flush()


def encode(msg: dict) -> bytes:
    return json.dumps(msg, ensure_ascii=False).encode("utf-8")


def decode(data: bytes) -> dict:
    return json.loads(data.decode("utf-8"))
