# PinProof · 嘉立创 EDA 原理图改版复核

#嘉立创EDA AI生态热身赛

原计划只把 `LED_A` 改名为 `LED_IN`。新网名拼对了，R1 却从 1 kΩ 变成 10 kΩ，测试点 TP2 还断了线。

PinProof 让原理图作者先从旧图列出允许的改动，再让评审者把新图与清单逐脚核对。报告分开列出**已完成、漏改、计划外**三组结果，附原值、目标值或实际值，以及图页坐标和同网引脚。工具直接读取嘉立创 EDA 专业版的文件夹工程，全程离线，不改写图纸。

[观看 87 秒演示](https://arrebolwind.github.io/pinproof/) · [40 秒连续终端实录](https://arrebolwind.github.io/pinproof/terminal-v020.mp4) · [离线 MP4](docs/intent-v020.mp4) · [目标验收表](docs/acceptance.md) · [公开工程核验](docs/public-checks.md) · [MIT 许可](LICENSE)

[试填改动清单](https://arrebolwind.github.io/pinproof/case-plan.html) · [查看问题版](https://arrebolwind.github.io/pinproof/case-extra.html) · [对照修复版](https://arrebolwind.github.io/pinproof/case-fixed.html)

## 用一条命令复现六个案例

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

### 单独复核三个结果

先按上方命令生成六组输入。下面三条命令分别运行，沿用同一份清单。它们只读取已生成的样例，不会覆盖报告。[连续终端实录](docs/terminal-v020.mp4)记录了这三次操作。

**04 · 发现计划外改动**　预期退出码 1。网名更改已完成，R1 的两只脚和 TP2.1 共三项仍需复核。

```sh
python -m pinproof compare out/intent/inputs/base/lamp.eprj3 out/intent/inputs/extra/lamp.eprj3 --intent out/intent/intent-rename.json
```

**05 · 复核修复版**　预期退出码 0。已完成 3 项，漏改、计划外各 0 项。

```sh
python -m pinproof compare out/intent/inputs/base/lamp.eprj3 out/intent/inputs/fixed/lamp.eprj3 --intent out/intent/intent-rename.json
```

**06 · 检出过期清单**　预期退出码 2。换用已修复的图纸作为基准，原清单失效，工具停止判定。请先确认旧图与清单的版本，再决定是否重建清单。

```sh
python -m pinproof compare out/intent/inputs/fixed/lamp.eprj3 out/intent/inputs/rename/lamp.eprj3 --intent out/intent/intent-rename.json
```

## 从旧图制作清单

以下命令沿用上面的样例。实际使用时，先保存旧版和新版两份独立工程，保留各自的 `.eprj3`、`sch` 目录及图页。**制作清单只读取旧图。** 以下两种方式任选一种。

**在浏览器里选引脚**

```sh
python -m pinproof plan out/intent/inputs/base/lamp.eprj3 --html out/edit.html
```

打开 `out/edit.html`，搜索 `D1.1`，选择「整网改名」，输入 `LED_IN`。检查受影响的三只脚，点「加入清单」，再点「下载清单 JSON」。将下载的 `pinproof.intent.json` 保存为 `out/plan.json`。编辑器需启用本地 JavaScript，支持调整单脚网名或脚名、修改整件料号或元件值，也可撤销上次操作。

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

`pinproof.intent/v1` 的 `changes` 以 `pin` 和 `field` 为键，每项写明 `from`、`to`。字段支持命名网 `net`、料号 `part`、元件值 `value`、脚名 `role`。同一脚的同一字段只能写一次。实际改到第三个值时，未实现的目标计入漏改，实际变化计入计划外。

`plan` 生成的 `baseline` 是已读引脚身份、脚名、料号、元件值、网名和连接分组的 SHA-256 摘要。只改坐标、文件名或保存历史且上述信息不变时，清单仍可使用。旧图的受检信息改变后，先确认基准，再重新制订计划。手写清单可省略 `baseline`，此时仅核实各项原值，无法发现旧图中未列入清单的其他变化。

接入自动检查时读取 JSON 顶层 `status` 和 `intent.expected`、`intent.missing`、`intent.unexpected`。在清单模式下，漏改和计划外两组均为空才通过。`findings` 保留普通比较的差异明细，已获允许的改动仍可能出现在其中。

## 没有清单时

```sh
python -m pinproof inspect out/intent/inputs/base/lamp.eprj3
python -m pinproof verify out/intent/inputs/base/lamp.eprj3 examples/expected.json
python examples/replay.py
```

- `inspect` 列出含器件引脚的网络，样例为 6 个器件、10 脚、4 个网络。`verify` 核对[独立的逐脚网名表](examples/expected.json)，本例 10 脚一致。对照表应来自独立规范或编辑器导出，适用于每个脚都有明确网名的工程。
- 不带 `--intent` 的 `compare` 用于浏览两版差异。普通改名默认只提示，`--strict-names` 可让它触发复核。[普通比较演示](examples/replay.py)在新目录 `out/replay` 重放 10 次命令，涵盖 LED 极性对换、支路断开、标签误并和不支持的总线等情形。

## 适用范围

- 支持文件夹工程 `.eprj3` 和独立图页 `.esch2`。多份原理图用 `--schematic 名称` 选择，比较时两版使用同一名称。单页结果只覆盖本页。多页需要明确的同名网络跨页设置。
- 依据位号和脚号识别引脚，读取正交导线、网名、电源标志及部分单页网络端口。无名网络可检查分组变化，不能直接作为改名清单的起点或终点。新增、删除引脚会列为计划外变化。
- 总线、层次块、斜线、歧义端口、重复脚号及部分镜像旋转组合会停止判定。公开 H610 样例的 34 页分别通过页内交叉验证，整图跨页连接仍无法确定。详见[公开工程核验](docs/public-checks.md)。
- 清单和报告可能含位号、网名、料号或坐标，请按工程保密要求保存。工具不检查原设计是否正确、PCB 实际铜连接或上板功能，仍需按项目流程完成电气和实物验证。

## 开发与许可

PinProof 参加[嘉立创 EDA 工具生态赛道](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)。2026 年 12 月 25 日的预研版提供连接差异比较。立项后增加了带基准标识的改动清单、离线编辑器、逐脚意图核验和公开工程交叉验证。代码、测试、演示和文稿有 Codex 辅助，工具运行时不调用大模型。

项目代码采用 [MIT 许可](LICENSE)。公开工程保留原作者许可。格式参考 [EasyEDA 文件夹工程说明](https://github.com/easyeda/easyeda-eprj3-format)和[日志格式说明](https://github.com/easyeda/easyeda-client-cli/blob/main/easyeda-format.md)。本项目与嘉立创官方无隶属关系。
