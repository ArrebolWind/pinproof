# 公开工程的引脚连接能否对上

2026 年 12 月 27 日，用 PinProof 0.2.0 复算两份公开工程。原理图读取器从图页重建连接，另一条读取路径只看 PCB 中的焊盘网络分配。逐页比较两边包含的引脚集合及分组，**共 35 页、6,628 个原理图引脚、2,526 个页内分组一致**。

| 工程 | 一致页数 | PCB 器件 | 实体焊盘 | 原理图引脚 | 一致的页内分组 | 输入未改写 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [H610 实测 JSON](h610-page-check.json) | 34/34 | 1,060 | 6,529 | 6,503 | 2,483 | 是 |
| [BREATH-555 实测 JSON](breath-page-check.json) | 1/1 | 42 | 128 | 125 | 43 | 是 |

**同一页的引脚如何分组**是本次验证的问题。H610 的 PCB 中有 534 个网名出现在多页，原理图没有给出足以确认端口作用域的设置。直接读取整个 H610 工程，`inspect` 返回 2。逐页结果不用于推断跨页连接。

## 自己复算

1. 取得对应的原始目录。[EasyEDA 官方查看器 H610 样本](https://github.com/easyeda/easyeda-viewer/tree/6afb7258e8e46bd636240e8113a48a883f9488f8/samples/H610-eprj3)来自 [Apache-2.0 仓库](https://github.com/easyeda/easyeda-viewer/blob/6afb7258e8e46bd636240e8113a48a883f9488f8/LICENSE)。[BREATH-555 的 project 目录](https://github.com/fxiosite/lceda-eprj-refactor/tree/d6847c0efcb373d6e94bea496f2301860864c42a/cases/T1-breath555/project)来自 [MIT 仓库](https://github.com/fxiosite/lceda-eprj-refactor/blob/d6847c0efcb373d6e94bea496f2301860864c42a/LICENSE)。原始工程由上游提供，未打包进 PinProof。
2. 保留目录中的一份 `.eprj3` 及其配套 `sch`、`pcb` 子目录。校验摘要时保留原始换行格式，避免自动转换。脚本不会执行样本目录中的代码。
3. 在可信的 PinProof 仓库根目录执行下列命令。将引号内的目录替换成实际路径。可把两个样本放在 PinProof 目录的同级，如下例所示。

```sh
python -I -S -B -X utf8 examples/verify_public_project.py "../H610-eprj3"
python -I -S -B -X utf8 examples/verify_public_project.py "../T1-breath555/project"
```

正常匹配返回 0，输出中 `result` 为 `match`，`scope` 为 `page-local`。资料不足、身份冲突或分组不一致时返回 2。输出只含统计量及摘要。可先比较 `source_set_sha256`，再核对上表与各份 JSON 中的字段。摘要依次使用工程清单、PCB 和按图页 UUID 排序的各图页，把每个文件的 SHA-256 原始摘要拼接后再求一次 SHA-256。

## 如何解释计数

[复算脚本](../examples/verify_public_project.py)先核对板卡和图页 UUID，再按[焊盘网络的四段键](https://prodocs.lceda.cn/cn/format/primitives/footprint/pad_net/)验证每个元件、封装内焊盘 ID 和编号。属于同一逻辑脚的多个焊盘必须分配到同一网络。它只保留本页应出现的逻辑脚，再逐组比较成员。比较两个空网脚时，各自作为独立节点，不能因名字都为空就连在一起。

| 原理图引脚的网名依据 | H610 | BREATH-555 |
| --- | ---: | ---: |
| 两边有相同的明示网名 | 5,091 | 69 |
| 两边均为空网，按脚隔离 | 794 | 13 |
| 图页未明示，PCB 名以 `$` 开头，只核对分组 | 618 | 43 |
| 合计 | 6,503 | 125 |

H610 另有 26 个只在 PCB 出现且未分配网络的脚。794 个空网脚不能直接解释为 794 个明确的未连接标记。BREATH-555 的 128 个实体焊盘归并后为 125 个逻辑脚，PCB 与原理图之间没有额外空脚。

## 能读多少种输入

另一次兼容性检查覆盖上述两项、[官方查看器的 X86-PC 与 RA6E2](https://github.com/easyeda/easyeda-viewer/tree/6afb7258e8e46bd636240e8113a48a883f9488f8/samples)及[官方转换器样例](https://github.com/easyeda/kicad-to-easyeda-eprj3/tree/c9ee416a8cf52bae403d70e8fabe6d6b08e52ddd/example/easyeda/easyeda-eprj3-project)。78 个单页、5 个默认工程、4 次指定子图，共 87 次 `inspect`，其中 38 次可读、49 次拒绝。整图成功的只有 BREATH-555。单页可读只表示有结果，不能用作正确率。

旧版页面可能省略坐标方向。读取器按[图元坐标说明](https://prodocs.lceda.cn/en/format/primitives/sch_page/component/)处理屏幕坐标和旋转方向。混合坐标系、缺失且无法从内嵌器件恢复的符号、含义不明确的空值和部分镜像转角组合仍会中止。核验不检查 PCB 铜线、铺铜、实物功能或电气规则。

[返回使用说明](../README.md) · [查看各项验收](acceptance.md)
