"""Backups kept somewhere other than the server, so losing the server does not lose the books.

Works with any S3-compatible storage (AWS S3, Cloudflare R2, Backblaze B2, Wasabi, MinIO). Off until PAYFLOW_S3_BUCKET is set.
Files are compressed and, if PAYFLOW_BACKUP_KEY is set, ENCRYPTED before they leave the server (the storage provider
cannot read them). Keep that key somewhere safe and separate: without it the backups cannot be opened.
"""
from __future__ import annotations

import gzip
import os
import re
from pathlib import Path

KEEP = int(os.getenv("PAYFLOW_OFFSITE_KEEP", "30"))


def enabled() -> bool:
    return bool(os.getenv("PAYFLOW_S3_BUCKET"))


def encrypting() -> bool:
    return bool(os.getenv("PAYFLOW_BACKUP_KEY"))


def generate_key() -> str:
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()


def _fernet():
    from cryptography.fernet import Fernet
    return Fernet(os.environ["PAYFLOW_BACKUP_KEY"].encode())


def _prefix() -> str:
    p = os.getenv("PAYFLOW_S3_PREFIX", "payflow/").strip().lstrip("/")
    return p if not p or p.endswith("/") else p + "/"


# ---- the four places that touch the network (tests replace these) ----
def _client():
    import boto3
    return boto3.client("s3", endpoint_url=os.getenv("PAYFLOW_S3_ENDPOINT") or None, region_name=os.getenv("PAYFLOW_S3_REGION") or "us-east-1")


def _put(key: str, data: bytes) -> None:
    _client().put_object(Bucket=os.environ["PAYFLOW_S3_BUCKET"], Key=key, Body=data)


def _get(key: str) -> bytes:
    return _client().get_object(Bucket=os.environ["PAYFLOW_S3_BUCKET"], Key=key)["Body"].read()


def _list(prefix: str) -> list[dict]:
    out, token = [], None
    while True:
        kw = {"Bucket": os.environ["PAYFLOW_S3_BUCKET"], "Prefix": prefix, **({"ContinuationToken": token} if token else {})}
        r = _client().list_objects_v2(**kw)
        out += [{"key": o["Key"], "modified": o["LastModified"], "size": o["Size"]} for o in r.get("Contents", [])]
        if not r.get("IsTruncated"):
            return out
        token = r["NextContinuationToken"]


def _delete(keys: list[str]) -> None:
    for i in range(0, len(keys), 500):
        _client().delete_objects(Bucket=os.environ["PAYFLOW_S3_BUCKET"], Delete={"Objects": [{"Key": k} for k in keys[i:i + 500]]})


# ---- what we do with them ----
def business_of(filename: str) -> str:
    """'main-20261213-1400.db' -> 'main'; 'bakare-fresh-20261213-1400.db' -> 'bakare-fresh'."""
    m = re.match(r"^(.*?)-\d{8}-\d{4,6}\.", filename)
    return m.group(1) if m else Path(filename).stem


def pack(path: Path) -> tuple[str, bytes]:
    data = gzip.compress(Path(path).read_bytes(), compresslevel=6)
    name = Path(path).name + ".gz"
    if encrypting():
        data, name = _fernet().encrypt(data), name + ".enc"
    return name, data


def unpack(name: str, data: bytes) -> bytes:
    if name.endswith(".enc"):
        if not encrypting():
            raise RuntimeError("These backups are encrypted. Set PAYFLOW_BACKUP_KEY to the key used when they were made.")
        try:
            data = _fernet().decrypt(data)
        except Exception as e:
            raise RuntimeError("That key does not open this backup.") from e
    return gzip.decompress(data) if (name.removesuffix(".enc")).endswith(".gz") else data


def upload(path: Path) -> str:
    name, data = pack(path)
    key = f"{_prefix()}{business_of(Path(path).name)}/{name}"
    _put(key, data)
    return key


def prune(business: str, keep: int = KEEP) -> int:
    rows = sorted(_list(f"{_prefix()}{business}/"), key=lambda r: r["modified"])
    old = [r["key"] for r in rows[:-keep]] if keep > 0 else []
    if old:
        _delete(old)
    return len(old)


def upload_all(paths: list[Path]) -> dict:
    """Upload each file, then trim old copies. Returns {'uploaded': n, 'failed': [names]}. One failure never stops the rest."""
    done, failed = 0, []
    for p in paths:
        try:
            upload(p)
            prune(business_of(Path(p).name))
            done += 1
        except Exception as e:  # never put the error text from the provider into logs verbatim without the key
            failed.append(f"{Path(p).name}: {type(e).__name__}")
    return {"uploaded": done, "failed": failed}


def latest(business: str | None = None) -> list[dict]:
    rows = _list(_prefix() + (f"{business}/" if business else ""))
    return sorted(rows, key=lambda r: r["modified"], reverse=True)


def download(key: str, dest: Path) -> Path:
    data = unpack(key.rsplit("/", 1)[-1], _get(key))
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    dest.chmod(0o600)
    return dest
