"""install.sh maps a glibc POWER host to the linux-ppc64le uv pin."""

import json
import struct
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.platforms("linux")

ROOT = Path(__file__).resolve().parents[3]

# The probe ELF goes in through uv_bootstrap_target's trailing arguments, so
# the host's own /bin/sh never decides; ldd claims glibc so a musl verdict can
# only come from the ELF interpreter.
_SCRIPT = r"""
source "$1" --manifest >/dev/null
uname() { case "$1" in -m) echo ppc64le ;; -s) echo Linux ;; esac; }
ldd() { echo "ldd (GNU libc) 2.42"; }
target="$(uv_bootstrap_target "$2")" || { echo refused; exit 0; }
uv_bootstrap_pin "$target"
printf '%s\n%s\n%s\n' "$target" "$UV_PIN_URL" "$UV_PIN_SHA256"
"""


def _elf64(interp: str) -> bytes:
    """Minimal ELF64 little-endian image whose only segment is PT_INTERP."""
    data = interp.encode() + b"\x00"
    ehdr = bytearray(64)
    ehdr[0:4] = b"\x7fELF"
    ehdr[4] = 2  # ELFCLASS64
    ehdr[5] = 1  # ELFDATA2LSB
    struct.pack_into("<Q", ehdr, 0x20, 64)  # e_phoff
    struct.pack_into("<HH", ehdr, 0x36, 56, 1)  # e_phentsize, e_phnum
    phdr = bytearray(56)
    struct.pack_into("<I", phdr, 0, 3)  # PT_INTERP
    struct.pack_into("<Q", phdr, 8, 120)  # p_offset
    struct.pack_into("<Q", phdr, 32, len(data))  # p_filesz
    return bytes(ehdr + phdr) + data


def _bootstrap(tmp_path: Path, loader: str) -> list[str]:
    probe = tmp_path / "sh"
    probe.write_bytes(_elf64(loader))
    result = subprocess.run(
        ["bash", "-c", _SCRIPT, "_", str(ROOT / "scripts" / "install.sh"), str(probe)],
        check=True, capture_output=True, text=True,
    )
    return result.stdout.splitlines()


def test_glibc_ppc64le_selects_the_pinned_ppc64le_uv(tmp_path):
    row = json.loads((ROOT / "pm" / "lock.json").read_text(encoding="utf-8-sig"))["packages"]["uv"]["artifacts"]["linux-ppc64le"]
    assert _bootstrap(tmp_path, "/lib64/ld64.so.2") == ["linux-ppc64le", row["url"], row["sha256"]]


def test_musl_ppc64le_is_refused_not_given_the_glibc_uv(tmp_path):
    assert _bootstrap(tmp_path, "/lib/ld-musl-powerpc64le.so.1") == ["refused"]
