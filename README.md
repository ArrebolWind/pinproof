# PinProof · 嘉立创 EDA 原理图改版复核

#嘉立创EDA AI生态热身赛

原计划只把 `LED_A` 改名为 `LED_IN`。新网名拼对了，R1 却从 1 kΩ 变成 10 kΩ，测试点 TP2 还断了线。

PinProof 让原理图作者先从旧图列出允许的改动，再让评审者把新图与清单逐脚核对。报告分开列出**已完成、漏改、计划外**三组结果，附原值、目标值或实际值，以及图页坐标和同网引脚。工具直接读取嘉立创 EDA 专业版的文件夹工程，全程离线，不改写图纸。

**0.3.0rc3 为独立预览分支，未替换原交件。** [Windows 使用说明](docs/desktop.md) · [RC2 变更、旧清单迁移与公开样本复算](docs/revision-rc2.md) · [MIT 许可](LICENSE)

**原交件 0.2.0**　[源码快照](https://github.com/ArrebolWind/pinproof/tree/230d552e82c1463766c9983e4d3034aa29897f69) · [87 秒演示](https://arrebolwind.github.io/pinproof/) · [离线 MP4](docs/intent-v020.mp4) · [验收表](docs/acceptance.md) · [页内核验记录](docs/public-checks.md)

**原版在线示例 0.2.0**　[试填改动清单](https://arrebolwind.github.io/pinproof/case-plan.html) · [查看问题版](https://arrebolwind.github.io/pinproof/case-extra.html) · [对照修复版](https://arrebolwind.github.io/pinproof/case-fixed.html)

## 逐页核对原理图和 PCB

![D1.1 和 D1.2 在 PCB 侧交换，两组依然各三只脚](docs/pad-swap.svg)

**橙线表示保存的网名不同。** D1.1 在原理图上属于 LED_IN，到了 PCB 却分给了 OUT。D1.2 正好相反。图中只画两组受影响的引脚，连线表示分配关系，不表示实际铜线。

在「对照 PCB 焊盘」中选一份同时含原理图和 PCB 的文件夹工程。先试「试跑错接版」，看 D1 的两个焊盘接到哪里，再试「试跑同步版」。对有显式网名的引脚，既检查网名，也复核本页同组的其他成员。两边各两组、各三只脚，即使数量一样，成员互换也能被指出。

```sh
python examples/board_demo.py out/board-demo
python -m pinproof board out/board-demo/swap/lamp.eprj3 --html out/pads.html --json out/pads.json
```

示例故意交换 D1.1 和 D1.2 的网络，命令返回 1。两份报告只能另存到工程目录外的新文件。查看[详细用法与 10 项样本检查](docs/board.md)。仅比对保存的网络分配，不检查铜线、跨页连接或电气功能。

### 复现与反馈

在源码根目录执行 `python -B -X utf8 -m unittest discover -s tests`。Windows x64、Python 3.13.2 下运行 126 项测试无跳过。无图形环境时部分桌面测试会跳过。四份合成输入的退出码和公开样本对照见[焊盘核对验收表](docs/board.md)。

如结果与预期不符，欢迎在 Issues 留下版本、使用模式、合成样例名、预期结果和实际结果。请先用合成样例复现，去掉个人信息、私有工程和目录名。

## Windows 桌面试用版

在带 Tk 的 Python 环境运行 `python -m pinproof.desktop`。如有 Windows x64 便携包，先完整解压，双击 `PinProof.exe`。依次点「试跑问题版」「保存并打开报告…」，看完后再点「试跑修复版」。

问题版里，R1 两只脚共用一次改值，TP2.1 脱离 OUT 单列。桌面与 HTML 提示 **2 项待复核**，HTML 明细和 JSON 保留 **3 条计划外记录**。在 HTML 里点「意外改动」进入明细，点引脚旁的 ↘ 查看位置与连接，再点「↑ 回到摘要」。只有同位号、同字段、前后值都相同的元件值、供应商料号或厂商型号意外改动才会合并展示。

**沿用旧清单时请先核对基准。** RC2 分开检查供应商料号和厂商型号，也读取内嵌库默认值。旧锁未单独覆盖厂商型号，不能证明当初的型号，当前版本可能拒绝旧清单。保留原清单，找回当时保存的原始旧图，人工复核属性和改动意图，再用当前版本从旧图重做清单。不要删除或替换 `baseline` 来绕过核对。

## 先跑一个案例

安装 Python 3.10 或更高版本，下载或克隆仓库，在项目根目录执行。只用 Python 标准库，无需安装 EDA 客户端或配置模型密钥。

```sh
python examples/intent_replay.py
```

打开 **`out/intent/04-extra.html`**。三只脚都按计划改了网名，另有三条意外改动。R1 的阻值影响 `R1.1` 和 `R1.2` 两只脚，`TP2.1` 则从 `OUT` 变为独立无名节点。再看 `05-fixed.html`，恢复阻值和连线后，计划内更名仍然保留。

| 案例 | 已完成 | 漏改 | 计划外 | 核验退出码 |
| --- | ---: | ---: | ---: | ---: |
| 01 · 忘记改名 | 0 | 3 | 0 | 1 |
| 02 · 仅按计划改名 | 3 | 0 | 0 | 0 |
| 03 · 错拼为 `LED_INN` | 0 | 3 | 3 | 1 |
| 04 · 改名正确，另有阻值变化和断线 | 3 | 0 | 3 | 1 |
| 05 · 修复后复验 | 3 | 0 | 0 | 0 |
| 06 · 基准已经换版，清单过期 | — | — | — | 2 |

[演示脚本](examples/intent_replay.py)用合成连接记录生成输入和修复版本。它先从旧图生成清单，与[预期清单](examples/intent-rename.json)比对，再运行六次核验。全部符合预期时，脚本本身返回 0。输出目录含 `plan.html`、前五例的 HTML 和 JSON 报告、`06-stale.txt`、`session.txt` 和 `summary.json`。再次运行请指定新目录，例如 `python examples/intent_replay.py --out out/second`。

## 从旧图制作清单

以下命令沿用上面的样例。实际使用时，先保存旧版和新版两份独立工程，保留各自的 `.eprj3`、`sch` 目录及图页。**制作清单只读取旧图。** 以下两种方式任选一种。

**在浏览器里选引脚**

```sh
python -m pinproof plan out/intent/inputs/base/lamp.eprj3 --html out/edit.html
```

打开 `out/edit.html`，搜索 `D1.1`，选择「整网改名」，输入 `LED_IN`。检查受影响的三只脚，点「加入清单」，再点「下载清单 JSON」。将下载的 `pinproof.intent.json` 保存为 `out/plan.json`。编辑器需启用本地 JavaScript，支持调整单脚网名或脚名，也可按位号修改元件值、供应商料号或厂商型号。加入前请核对涉及的全部引脚。

**用命令直接改整网名称**

```sh
python -m pinproof plan out/intent/inputs/base/lamp.eprj3 --rename LED_A LED_IN --json out/plan.json
```

`--rename` 会把原网上的每个引脚写入清单。原网须唯一，新名称须未占用。可重复指定多组更名。省略 `--rename` 并输出 JSON 会生成空清单，适合只允许移动图元、要求连接和受检属性不变的改版。

### 核对新图

```sh
python -m pinproof compare out/intent/inputs/base/lamp.eprj3 out/intent/inputs/extra/lamp.eprj3 --intent out/plan.json --html out/review.html --json out/review.json
python -m pinproof compare out/intent/inputs/base/lamp.eprj3 out/intent/inputs/fixed/lamp.eprj3 --intent out/plan.json
```

第一条返回 1，打开 `out/review.html` 查看意外改动。第二条核对修复版，返回 0。命令行输出文件须位于已有目录，且不能覆盖同名文件。只想重看结论时可省略 `--html` 和 `--json`。

| 退出码 | 含义 | 评审动作 |
| --- | --- | --- |
| 0 | 按本次规则通过 | 检查计划本身是否正确 |
| 1 | 存在待复核项 | 定位差异，确认意图或修图后重跑 |
| 2 | 输入不支持、清单失效或输出失败 | 检查错误原因，不能据此放行 |

### 清单与基准

`pinproof.intent/v1` 的 `changes` 以 `pin` 和 `field` 为键，每项写明 `from`、`to`。支持命名网 `net`、脚名 `role`、元件值 `value`、供应商料号 `part` 和厂商型号 `mpn`。同一脚的同一字段只能写一次。实际改到第三个值时，未实现的目标计入漏改，实际变化计入计划外。

`part` 只取 `Supplier Part`，`mpn` 只取 `Manufacturer Part`。两者独立核对。厂商名称 `Manufacturer` 不在核对范围内。三个器件属性逐字段读取，优先取实例上的显式属性，再看内联属性，最后看所引用的内嵌库。显式空字符串保留为空，不用库值回填。

`plan` 生成的 `baseline` 是已读引脚身份、脚名、供应商料号、元件值、非空厂商型号、网名和连接分组的 SHA-256 摘要。只改坐标、文件名或保存历史且上述信息不变时，清单仍可使用。对未带 `baseline` 的手写清单，程序仅核实各项原值，无法发现旧图中未列入清单的其他基准变化。

接入自动检查时读取 JSON 顶层 `status` 和 `intent.expected`、`intent.missing`、`intent.unexpected`。在清单模式下，漏改和计划外两组均为空才通过。`findings` 保留普通比较的差异明细，已获允许的改动仍可能出现在其中。

## 没有清单时

```sh
python -m pinproof inspect out/intent/inputs/base/lamp.eprj3
python -m pinproof verify out/intent/inputs/base/lamp.eprj3 examples/expected.json
python examples/replay.py
```

- `inspect` 列出含器件引脚的网络，样例为 6 个器件、10 脚、4 个网络。`verify` 核对[独立的逐脚网名表](examples/expected.json)，本例 10 脚一致。对照表应来自独立规范或编辑器导出，适用于每个脚都有明确网名的工程。相同网名分属多组连接时需复核。
- 对照表顶层只接受 `rows`。每行必填 `ref`、`pins`，可选 `lcsc` 核对供应商料号、`mpn` 核对厂商型号。未提供的可选项不核对，未知键会被拒绝。见[格式示例](docs/revision-rc2.md)。
- 不带 `--intent` 的 `compare` 用于浏览两版差异。普通改名默认只提示，`--strict-names` 可让它触发复核。[普通比较演示](examples/replay.py)在新目录 `out/replay` 重放 10 次命令，涵盖 LED 极性对换、支路断开、标签误并和不支持的总线等情形。

## 适用范围

- 支持文件夹工程 `.eprj3` 和独立图页 `.esch2`。多份原理图用 `--schematic 名称` 选择，比较时两版使用同一名称。单页结果只覆盖本页。多页需要明确的同名网络跨页设置。
- 依据位号和脚号识别引脚，读取正交导线、网名、电源标志及部分单页网络端口。无名网络按实际成员分组，不能直接作为改名清单的起点或终点。两组无名双脚连接交叉换接、无法定位哪端改动时，报告会列出四只脚供复核。新增、删除引脚会列为计划外变化。
- 总线、层次块、斜线、歧义端口、重复脚号及部分镜像旋转组合会停止判定。公开 H610 样例 34 页分别通过页内核验。单独的[只读跨页实验](docs/revision-rc2.md)发现同名导线跨页合并时 1,840 组与 PCB 焊盘网络分配相符。端口作用域仍不明确，常规整图 `inspect` 返回 2。
- 清单和报告可能含位号、网名、料号或坐标，请按工程保密要求保存。工具不检查原设计是否正确、PCB 实际铜连接或上板功能，仍需按项目流程完成电气和实物验证。

## 开发与许可

PinProof 参加[嘉立创 EDA 工具生态赛道](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)。2026 年 12 月 25 日的预研版提供连接差异比较。立项后增加了带基准标识的改动清单、离线编辑器、逐脚意图核验和公开工程交叉验证。代码、测试、演示和文稿有 Codex 辅助，工具运行时不调用大模型。

项目代码采用 [MIT 许可](LICENSE)。公开工程保留原作者许可。格式参考 [EasyEDA 文件夹工程说明](https://github.com/easyeda/easyeda-eprj3-format)和[日志格式说明](https://github.com/easyeda/easyeda-client-cli/blob/main/easyeda-format.md)。本项目与嘉立创官方无隶属关系。
