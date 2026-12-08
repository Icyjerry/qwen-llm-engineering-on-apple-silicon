# Licensing and third-party materials

Copyright 2026 Icyjerry. The original software in this repository is licensed under the Apache License, Version 2.0 (SPDX: Apache-2.0). This covers the author's benchmark and reproduction scripts, Pi launcher and extensions, plotting code, tests, original fixture code and original changes to upstream code. The full terms, including the patent grant in section 3, are in the [root license](LICENSE).

The author reserves copyright in the articles and their translations, documentation prose, published figures, and the published data and task text to the extent those rights exist. The software license applies to the code that reads the data or draws the figures. Code quoted from an identifiable source keeps that source's license.

## Upstream material

| Material | Origin and terms |
| --- | --- |
| Source context in the two Splash patches, and Splash code used by the build and replay scripts | The diffs are against Splash 1.7.8, commit `5c70870d77156074615081e173eecc09db3fee31`. The MoE patch changes the benchmark, Metal backend and gate/up kernel. The teacher-trace patch changes the teacher benchmark and runtime instrumentation. The build scripts also assemble code from the reader's Splash checkout. Retain the [upstream Apache-2.0 license](pi-bench/patches/Splash-LICENSE.txt) and [third-party notices](pi-bench/patches/Splash-THIRD_PARTY_NOTICES.txt). Both were checked byte for byte against the [tagged source](https://github.com/incoai/splash/tree/1.7.8). |
| Pi and oMLX | The harness registers extensions with an installed Pi and calls a local oMLX service. Each project distributes its own implementation under its own terms. [Pi 0.73.0, MIT](https://github.com/earendil-works/pi/blob/v0.73.0/LICENSE) · [oMLX 0.8.6rc1, Apache-2.0](https://github.com/jundot/omlx/blob/v0.8.6rc1/LICENSE) |
| Source-reading exercises | The fixture builders and source probe read from the local Python, PyPA packaging, Go and LLVM installations for applicable cases. The published fingerprints identify the measured inputs. Any source files copied to an experiment workspace retain their upstream terms. [Fixture builder](pi-harness/evaluation/lab/build_cases.py) · [Go fixture](pi-harness/evaluation/lab/go_source_case.py) · [Source probe](pi-harness/evaluation/source_probe.py) |
| Model checkpoints | The benchmark scripts refer to separately distributed model weights. Their respective repositories provide the downloads and terms. [Qwen4 oQ4e](https://huggingface.co/mlx-community/Qwen4-35B-A3B-oQ4e-mtp) · [RadixArk DFlash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2) |

## 中文说明

本仓库原创软件采用 Apache-2.0，涵盖实验与复现脚本、Pi 启动器和扩展、绘图程序、测试、原创样例代码以及对上游代码的原创修改。上游代码及其声明沿用各自的许可。作者保留对文章及译文、说明文字、成图、发布数据与任务文本所享有的著作权。许可全文及第三方材料见上表。
