"""Prepare the local S3 server of compose's production-like `app` profile.

Creates the public media bucket and the private bucket, then copies the dev media/
folder (mounted at /seed-media) into the media bucket, so the dev database's photos
exist there too. Idempotent: existing objects are skipped. Generated thumbnails are not
copied (the app makes its own in S3).

Run by the `s3-init` service; reads the same AWS_* variables as config/settings/prod.py.
"""

import mimetypes
import os
import sys
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError, EndpointConnectionError

SEED = Path(os.environ.get("SEED_MEDIA", "/seed-media"))


def client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["AWS_S3_ENDPOINT_URL"],
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
        region_name=os.environ.get("AWS_S3_REGION_NAME") or "us-east-1",
    )


def ensure_bucket(s3, name: str) -> None:
    for _attempt in range(30):  # the server may still be starting
        try:
            s3.head_bucket(Bucket=name)
            return
        except ClientError:
            s3.create_bucket(Bucket=name)
            return
        except EndpointConnectionError:
            time.sleep(1)
    sys.exit(f"S3 server not reachable at {os.environ['AWS_S3_ENDPOINT_URL']}")


def existing_keys(s3, bucket: str) -> set[str]:
    keys = set()
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        keys.update(item["Key"] for item in page.get("Contents", []))
    return keys


def main() -> None:
    s3 = client()
    media = os.environ["AWS_STORAGE_BUCKET_NAME"]
    ensure_bucket(s3, media)
    ensure_bucket(s3, os.environ["AWS_PRIVATE_BUCKET_NAME"])
    if not SEED.is_dir():
        print("no seed media folder; buckets ready")
        return
    have = existing_keys(s3, media)
    copied = 0
    for path in sorted(SEED.rglob("*")):
        key = path.relative_to(SEED).as_posix()
        if not path.is_file() or "/thumbs/" in f"/{key}" or key in have:
            continue
        kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        extra = {"ContentType": kind, "CacheControl": "public, max-age=31536000, immutable"}
        s3.upload_file(str(path), media, key, ExtraArgs=extra)
        copied += 1
    print(f"buckets ready; {copied} files copied, {len(have)} already there")


if __name__ == "__main__":
    main()
