"""Prepare the single gate/up entry point for Metal's on-device source compiler."""
import argparse
from pathlib import Path
import re
import subprocess


shader = Path("runtime/metal/kernels/shared/moe_gguf.metal")
parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--stock", action="store_true", help="Use the unmodified Splash 1.7.8 shader")
parser.add_argument("--checkout", type=Path, required=True, help="Splash 1.7.8 checkout with the MoE patch applied")
args = parser.parse_args()
root = args.checkout.resolve()
body = (subprocess.check_output(["git", "show", f"1.7.8:{shader}"], cwd=root, text=True)
        if args.stock else (root / shader).read_text())
seen = set()


def include(match):
    header = root / "runtime" / match[1]
    if header in seen:
        return ""
    seen.add(header)
    return expand(header.read_text())


def expand(source):
    source = re.sub(r"^#pragma once\s*$", "", source, flags=re.MULTILINE)
    return re.sub(r'^#include "([^"]+)"\s*$', include, source, flags=re.MULTILINE)


# All other shaders, including the down pass, come from the release metallib.
entry = "moe_expert_gguf_m8_gate_up"
exports = r'template\s+\[\[host_name\("([^"]+)"\)\]\]\s+kernel\s+[^;]+;'
body = re.sub(exports, lambda m: m[0] if m[1] == entry else "", body)
args.output.write_text(expand(body))
