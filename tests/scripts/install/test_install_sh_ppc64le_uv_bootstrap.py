"""install.sh maps a glibc POWER host to the linux-ppc64le uv pin."""

import json
import struct
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.platforms("linux")

ROOT = Path(__file__).resolve().parents[3]

# The probe ELF goes in through uv_bootstrap_target's trailing arguments, so
# the host's own /bin/sh never decides; $2 holds per-test stubs for the
# fallbacks (ldd, the musl-loader glob).
_SCRIPT = r"""
source "$1" --manifest >/dev/null
uname() { case "$1" in -m) echo ppc64le ;; -s) echo Linux ;; esac; }
eval "$2"
target="$(uv_bootstrap_target "$3")" || { echo refused; exit 0; }
uv_bootstrap_pin "$target"
printf '%s\n%s\n%s\n' "$target" "$UV_PIN_URL" "$UV_PIN_SHA256"
"""

# ldd claims glibc, so a musl verdict can only come from the ELF interpreter.
_GLIBC_LDD = 'ldd() { echo "ldd (GNU libc) 2.42"; }'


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


def _bootstrap(tmp_path: Path, loader: str, stubs: str = _GLIBC_LDD) -> list[str]:
    probe = tmp_path / "sh"
    probe.write_bytes(_elf64(loader))
    result = subprocess.run(
        ["bash", "-c", _SCRIPT, "_", str(ROOT / "scripts" / "install.sh"), stubs, str(probe)],
        check=True, capture_output=True, text=True,
    )
    return result.stdout.splitlines()


def _ppc64le_uv() -> list[str]:
    row = json.loads((ROOT / "pm" / "lock.json").read_text(encoding="utf-8-sig"))["packages"]["uv"]["artifacts"]["linux-ppc64le"]
    return ["linux-ppc64le", row["url"], row["sha256"]]


def test_glibc_ppc64le_selects_the_pinned_ppc64le_uv(tmp_path):
    assert _bootstrap(tmp_path, "/lib64/ld64.so.2") == _ppc64le_uv()


def test_musl_ppc64le_is_refused_not_given_the_glibc_uv(tmp_path):
    assert _bootstrap(tmp_path, "/lib/ld-musl-powerpc64le.so.1") == ["refused"]


def test_glibc_ppc64le_interpreter_beats_a_musl_cross_loader_on_disk(tmp_path):
    # POWER glibc's loader is ld64.so.2, not ld-linux*. With no ldd and a musl
    # loader on disk (a cross toolchain), only the interpreter can say glibc.
    stubs = "ldd() { return 127; }; compgen() { return 0; }"
    assert _bootstrap(tmp_path, "/lib64/ld64.so.2", stubs) == _ppc64le_uv()
