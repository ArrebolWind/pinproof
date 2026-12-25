# PinProof · 嘉立创 EDA 原理图改版复核

#嘉立创EDA AI生态热身赛

> **预研原型 · 2026 年 12 月 25 日**
>
> 当前版本可离线对照两张图的连接关系。演示和验收记录均来自立项前的预研。按[活动流程](https://oshwhub.com/article/article_lmhssouw)，本项目拟在立项通过后开发改版意图核验功能。届时会用设计者提供的改动清单区分预期修改、遗漏和意外改动。当前版本尚未实现这项功能。

把图中的 LED 符号旋转 180°，两个脚依然接着导线，**四个网络还是四个网络**。真正需要确认的是 D1.1 阳极是否仍然连着 R1.2。

PinProof 给原理图设计者和代码评审者做这件事。传入两个嘉立创 EDA 专业版文件夹工程，工具从图页的符号引脚、导线和标签重建连接，列出改版前后的同网引脚和图页坐标。整条流程离线执行，不启动编辑器、不上传设计文件、不改写原理图。

[72 秒演示视频](docs/PinProof-demo.mp4) · [目标验收表](docs/acceptance.md) · [命令实录](docs/demo-session.txt) · [离线报告样例](docs/mixed.html)

![示例中的极性对换和测试点断线](docs/preview.png)

## 一分钟复现

需要 Python 3.10 或更高版本。下载仓库，解压，在项目根目录执行下面的命令。运行和测试只使用 Python 标准库，不需要安装软件包或取得 API 密钥。

```sh
python examples/replay.py
python -m unittest discover -s tests
```

第一个命令新建 `out/replay`，写入 8 组可检查的最小输入，再依次启动 10 次 CLI，逐次核对退出码。在本地打开 `out/replay/mixed.html` 查看导线示意图、改版坐标和同网引脚。机器可读结果在 `out/replay/mixed.json`，命令输出在 `out/replay/session.txt`。

样例生成器会拒绝覆盖已存在的目录。重复阅读结果可以直接运行下面的单项命令。要重新生成全部输入，先把旧结果目录移到别处，或换用新副本。

### 案例一 · 极性反接

```sh
python -m pinproof compare out/replay/base/lamp.eprj3 out/replay/reverse/lamp.eprj3
```

两版都是 6 个器件、10 个脚、4 个网络。D1.1 从 LED_A 移到 OUT，D1.2 从 OUT 移回 LED_A，报告一项极性对换，退出码 1。图纸上的 A 脚由 P1 (160, 60) 移到 P1 (200, 60)。

### 案例二 · 标签误并

```sh
python -m pinproof compare out/replay/base/lamp.eprj3 out/replay/merge/lamp.eprj3
```

将 OUT 的标签改成也在使用的 LED_A，线段坐标保持不动。4 个网络变成 3 个，报告一项网络合并和 6 个相关引脚，退出码 1。

### 案例三 · 复合故障与修复

```sh
python -m pinproof compare out/replay/base/lamp.eprj3 out/replay/mixed/lamp.eprj3
python -m pinproof compare out/replay/base/lamp.eprj3 out/replay/repair/lamp.eprj3
```

第一条命令同时发现 D1 反接和 TP2.1 断开，退出码 1。第二条读取已恢复连线的样例，旧的旋转记录仍保存在日志中，按记录版本重建后，退出码 0。修正版由样例生成器直接提供，PinProof 不会自动替你接线。

### 案例四 · 约束网名

```sh
python -m pinproof compare out/replay/base/lamp.eprj3 out/replay/rename/lamp.eprj3
python -m pinproof compare out/replay/base/lamp.eprj3 out/replay/rename/lamp.eprj3 --strict-names
```

LED_A 更名为 LED_IN，所有同网引脚不变。默认仅提示，退出码 0。若生产测试、固件或布线约束依赖网络名称，启用严格模式，退出码 1。使用先前其他网络的名称会触发复核。

### 案例五 · 不支持的图元

```sh
python -m pinproof compare out/replay/base/lamp.eprj3 out/replay/unsupported/lamp.eprj3
```

遇到总线 BUS 会明确停止，退出码 2。不输出通过结论。

## 在自己的工程上使用

先让编辑器完成保存，准备基准版和待核版两个独立目录。请保留工程里的 `sch` 子目录和全部图页。以下路径仅作示例。

```sh
python -m pinproof inspect old/Board.eprj3 --json before.json
python -m pinproof compare old/Board.eprj3 new/Board.eprj3 --html review.html --json review.json
python -m pinproof verify new/Board.eprj3 my-pin-table.json
```

* `inspect` 列出含器件引脚的网络，未连接的单脚也单独列出。
* `compare` 解析两份文件夹工程。一个工程中存在多份原理图时，使用 `--schematic 名称` 指定同名原理图。也可以单独指定两个 `.esch2` 文件，此时只对照单页。
* `verify` 核对独立准备的脚号与网名表。格式见 [expected.json](examples/expected.json)。`rows` 的每行写入 `ref`、`pins` 和可选 `lcsc`，每脚使用字符串数组 `["1", "LED_A"]`。这张表需要从编辑器导出结果或设计规范独立整理，适用于每个脚都有明确网名的设计。
* `--html` 和 `--json` 仅创建新文件。输出包含设计网名、位号、料号和坐标，请按工程的保密要求存放。

| 退出码 | 含义 | 评审动作 |
| --- | --- | --- |
| 0 | 对照通过，仍可有改名提示 | 查看提示与设计意图是否一致 |
| 1 | 发现需要复核的变化 | 根据明细表定位引脚，确认有意改动或修图 |
| 2 | 输入不完整、格式不支持或输出失败 | 先检查错误，不能据此放行 |

## 技术范围

* 以 `.eprj3` 的原理图、图页清单和图页 UUID 选取输入。按文档、图元类型、ID 和 ticket 合并日志，保留有效记录。
* 从内嵌符号的 PART、PIN 和 ATTR 计算器件引脚坐标。支持 Y 轴向上、正交角度、0° 或 180° 镜像，支持单层普通元件和电源标志。
* 在两轴上扫描线段区间，合并现有端点、引脚和电源坐标。纯十字相交不凭空增加节点。按图页设置合并同名标签，以 `位号.脚号` 为稳定身份比较分组。
* 借助两侧稳定的同网引脚或唯一网名，识别同件的互换。仅已确认角色为 A/K 或 ANODE/CATHODE 的互换归为极性变化。证据不足时保留拆分或合并的事实。
* 支持正交导线，不支持斜线、总线、层次块、Y 轴向下、重号、多种相互冲突的网名、90° 或 270° 与镜像的组合。多页要求清单明确跨页设置，关闭跨页且带全局电源标志的组合尚未校准。
* 当前采用严格坐标相等，超出小数点后 6 位的非零坐标将报告不支持。连接相同的纯布局移动可通过。被动件换脚也可能触发复核，需工程师判断。
* 不解析 PCB 铜皮、电气参数、完整 BOM 或所有库变体。基准版自身的错误仍可能沿用。工具只能检验已读图元对应的连接关系，不替代原厂 DRC、仿真或实物验证。

## 可复验记录与来源

[验收记录](docs/acceptance.md) 分别列出真实工程核对、程序化样例、随机测试的证据与限制。公开样例是自行编写的最小格式数据，省略符号绘图、封装和资源，适用于命令行复现，不能直接用于编辑器打样。演示为命令实录与实际导线图回放，无音频。

本项目拟参加工具生态赛道。预研原型的代码、测试、演示和技术文稿由 Codex 在项目作者授权下生成并运行。工具本身不接入大模型，不使用付费服务。代码采用 [MIT 许可](LICENSE)，运行时与自动化测试仅使用 Python 标准库。

格式依据 [官方文件夹工程说明](https://github.com/easyeda/easyeda-eprj3-format)、[日志格式说明](https://github.com/easyeda/easyeda-client-cli/blob/main/easyeda-format.md) 和 [原理图图元说明](https://github.com/easyeda/easyeda-format-skill/blob/main/skill_en/documents/SCH_PAGE.md)。本工具独立开发，与嘉立创官方无隶属关系。
