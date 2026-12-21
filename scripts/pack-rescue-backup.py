#!/usr/bin/env python3
"""
Pack essential Xiaomi Pad 8 Pro rescue & device-specific files into a single verified .zip archive
(typically ~110 MiB compressed) for private offline / cloud backup.

WARNING: The resulting archive contains your unique IDENTITY.BIN and proprietary Xiaomi boot images.
Store it ONLY in private storage — NEVER upload it to a public repository or public share link.
"""
import argparse
import hashlib
import os
import zipfile
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a SHA-256 verified minimal rescue backup zip.")
    parser.add_argument("--work", type=Path, required=True, help="Installer --work directory (contains backup/, identity/, sensors/, boot-target.img, install-state.json)")
    parser.add_argument("--memory-json", type=Path, required=True, help="Path to device piano-memory.json")
    parser.add_argument("--board-dir", type=Path, default=None, help="Optional custom board config directory (e.g. preview-only-piano-a)")
    parser.add_argument("--bundle-dir", type=Path, default=None, help="Optional bundle directory to include install.json, VERSION, unixnu.toml")
    parser.add_argument("--output", type=Path, required=True, help="Destination .zip path")
    args = parser.parse_args()

    items: list[tuple[Path, str]] = []

    def add_file(src: Path, arc: str) -> None:
        if not src.is_file():
            raise FileNotFoundError(f"Missing required file: {src}")
        items.append((src, arc))

    def add_tree(src_dir: Path, arc_prefix: str) -> None:
        if not src_dir.is_dir():
            raise FileNotFoundError(f"Missing required directory: {src_dir}")
        for p in sorted(src_dir.rglob("*")):
            if p.is_file():
                items.append((p, f"{arc_prefix}/{p.relative_to(src_dir).as_posix()}"))

    add_tree(args.work / "backup", "backup")
    add_file(args.work / "identity" / "IDENTITY.BIN", "identity/IDENTITY.BIN")
    sensors_pack = args.work / "sensors" / "piano-sensors.pack"
    if sensors_pack.is_file():
        add_file(sensors_pack, "sensors/piano-sensors.pack")
    add_file(args.memory_json, "device-config/piano-memory.json")
    if args.board_dir is not None:
        add_tree(args.board_dir, f"device-config/{args.board_dir.name}")

    for name in ("boot-target.img", "install-state.json", "trial-boot-report.log"):
        p = args.work / name
        if p.is_file():
            add_file(p, f"install-record/{name}")

    if args.bundle_dir is not None:
        for name in ("install.json", "VERSION", "unixnu.toml"):
            p = args.bundle_dir / name
            if p.is_file():
                add_file(p, f"install-record/bundle-meta/{name}")

    hashes = {arc: sha256_file(src) for src, arc in items}
    raw_total = sum(src.stat().st_size for src, _ in items)
    sha_txt = "\n".join(f"{hashes[arc]}  {arc}" for _, arc in items) + "\n"

    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = args.output.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr("SHA256SUMS.txt", sha_txt.encode("utf-8"))
        for src, arc in items:
            zf.write(src, arc)

    # Full readback verification of every archived file
    with zipfile.ZipFile(tmp_zip, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt zip member: {bad}")
        for _, arc in items:
            h = hashlib.sha256()
            with zf.open(arc) as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            if h.hexdigest() != hashes[arc]:
                raise RuntimeError(f"SHA-256 readback mismatch inside zip for {arc}")

    os.replace(tmp_zip, args.output)
    zip_sz = args.output.stat().st_size
    print(f"CREATED: {args.output}")
    print(f"Files packed: {len(items)} (+ SHA256SUMS.txt)")
    print(f"Uncompressed: {raw_total / (1024 * 1024):.2f} MiB -> Compressed: {zip_sz / (1024 * 1024):.2f} MiB")
    print(f"ZIP SHA-256:  {sha256_file(args.output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
