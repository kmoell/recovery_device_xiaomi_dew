#!/usr/bin/env python3
"""Fetch and verify the matching OS4 stock boot images for OrangeFox builds."""

import argparse
import hashlib
import json
import pathlib
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile

PAGE_URL = "https://mobileosupdates.com/hyperos/dew/version/OS4.0.8.0.XBNMIXM"
SIGN_URL = "https://mobileosupdates.com/wp-content/themes/hos2025/signed-link.php"
OBJECT_PATH = "parts/OS4.0.8.0.XBNMIXM.zip"
DOWNLOAD_HOST = "download.memeosupdates.com"
MAX_ARCHIVE_SIZE = 100_000_000
IMAGES = {
    "root_files/init_boot.img": (
        "init_boot.img",
        8_388_608,
        "2435a77e05cc322988af3c6f629ef62a943eeec1be3a9138831354c7911cec3e",
    ),
    "root_files/vendor_boot.img": (
        "vendor_boot.img",
        67_108_864,
        "de90956342aca4d00d194d8aa756a87210a22feaa595fdf679679b99700274b4",
    ),
}
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"


def request(url, *, referer=PAGE_URL, method="GET"):
    return urllib.request.Request(
        url,
        method=method,
        headers={
            "Accept": "application/json",
            "Referer": referer,
            "User-Agent": USER_AGENT,
            "X-Requested-With": "XMLHttpRequest",
        },
    )


def signed_download_url():
    query = urllib.parse.urlencode({"object": OBJECT_PATH})
    with urllib.request.urlopen(request(f"{SIGN_URL}?{query}"), timeout=30) as response:
        data = json.load(response)
    url = data.get("url")
    parsed = urllib.parse.urlsplit(url or "")
    params = urllib.parse.parse_qs(parsed.query)
    try:
        expiry = int(params.get("exp", ["0"])[0])
    except ValueError as error:
        raise ValueError("firmware server returned an invalid expiry") from error
    if (
        not data.get("ok")
        or parsed.scheme != "https"
        or parsed.hostname != DOWNLOAD_HOST
        or parsed.path != "/" + OBJECT_PATH
        or not params.get("sig")
        or expiry <= time.time()
    ):
        raise ValueError("firmware server returned an unexpected download URL")
    return url


def download_archive(destination):
    with urllib.request.urlopen(request(signed_download_url()), timeout=60) as response:
        length = response.headers.get("Content-Length")
        if length and int(length) > MAX_ARCHIVE_SIZE:
            raise ValueError("firmware image bundle exceeds the size limit")
        size = 0
        with destination.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_ARCHIVE_SIZE:
                    raise ValueError("firmware image bundle exceeds the size limit")
                output.write(chunk)
    if size == 0:
        raise ValueError("firmware image bundle is empty")


def extract_verified_images(archive, output_dir):
    with zipfile.ZipFile(archive) as bundle:
        entries = {entry.filename: entry for entry in bundle.infolist()}
        for member, (filename, expected_size, expected_hash) in IMAGES.items():
            entry = entries.get(member)
            if entry is None or entry.file_size != expected_size:
                raise ValueError(f"firmware bundle has an unexpected {filename}")
            output = output_dir / filename
            digest = hashlib.sha256()
            written = 0
            with bundle.open(entry) as source, output.open("wb") as destination:
                while chunk := source.read(1024 * 1024):
                    written += len(chunk)
                    if written > expected_size:
                        raise ValueError(f"{filename} exceeds its expected size")
                    digest.update(chunk)
                    destination.write(chunk)
            if written != expected_size or digest.hexdigest() != expected_hash:
                output.unlink(missing_ok=True)
                raise ValueError(f"{filename} failed its OS4.0.8.0.XBNMIXM SHA-256 check")
            print(f"Verified {filename}: {digest.hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=pathlib.Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dew-os4-", dir=args.output_dir) as temp:
        archive = pathlib.Path(temp) / "images.zip"
        download_archive(archive)
        extract_verified_images(archive, args.output_dir)


if __name__ == "__main__":
    main()
