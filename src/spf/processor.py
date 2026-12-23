"""Which processor runs this, and which of its features numpy uses.

numpy picks its code by processor, and the last binary digit of a power can
differ between them: with AVX-512, ``x ** 3`` is not always rounded as without.
A gradient-boosted tree can turn that digit into another split, so forecast
files record the processor, and ``spf audit --replay`` uses the same setting.
"""

from __future__ import annotations

import platform
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

# numpy's names for everything that needs AVX-512. Disabling them makes numpy
# round like on an x86 processor without AVX-512. Read when numpy is imported.
WITHOUT_AVX512 = {"NPY_DISABLE_CPU_FEATURES": "X86_V4 AVX512_ICL AVX512_SPR"}


def numpy_features() -> list[str]:
    """The optional CPU features numpy uses in this process."""
    return list(np.show_config(mode="dicts")["SIMD Extensions"]["found"])


def is_x86() -> bool:
    return platform.machine().lower() in ("x86_64", "amd64")


def uses_avx512() -> bool:
    return "X86_V4" in numpy_features()


def model_name() -> str | None:
    """The processor's name, or None if the system does not say."""
    try:
        if platform.system() == "Darwin":
            command = ["sysctl", "-n", "machdep.cpu.brand_string"]
            return subprocess.run(command, capture_output=True, text=True).stdout.strip() or None
        lines = Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    names = [line.partition(":")[2].strip() for line in lines if line.startswith("model name")]
    return names[0] if names else None


def describe() -> dict[str, Any]:
    """The processor as recorded in forecast files."""
    return {
        "model": model_name(),
        "machine": platform.machine(),
        "numpy_cpu_features": numpy_features(),
    }
