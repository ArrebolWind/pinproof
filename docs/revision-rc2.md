# PinProof 0.3.0rc2 · 旧清单迁移与复算

2026 年 12 月 29 日在本地候选副本核验。本页记录 RC2 当时的测试范围，未替换原交件。[原交件源码 0.2.0](https://github.com/ArrebolWind/pinproof/tree/230d552e82c1463766c9983e4d3034aa29897f69)、[原版录像 0.2.0](intent-v020.mp4)和[原版页内记录 0.2.0](public-checks.md)保留原样。

## 收到旧清单，先找回原始旧图

**旧锁没有单独覆盖厂商型号，不能据此证明制订清单时的型号。** RC2 仍使用 `pinproof.intent/v1`，但会把非空厂商型号纳入 `baseline`，也可能从内嵌库读到旧版遗漏的值。即使图纸文件未动，核对也可能因基准不一致返回 2。未引入这些差异的旧锁仍可能匹配。

1. 保留原清单和当时保存的完整旧版工程。核实图页、位号、脚号和原始属性。缺少原始旧图时，无法仅凭旧锁还原厂商型号。
2. 人工核对当时允许的变更。特别检查旧清单中写作 `part` 的内容属于供应商料号还是厂商型号。两者现在要分别列出。
3. 用 RC2 对原始旧图运行 `plan`，或点「用旧版制作清单…」。按复核后的意图重新制作，另存 JSON，再与新版比较。不要删除、手填或替换旧清单的 `baseline`。从新版反推清单会把待查改动带入基准。

本地迁移验证使用两种合成图页，每种分别只改元件值、供应商料号、厂商型号，合计六例。旧锁均被拒绝，CLI 返回 2。用原始旧图重新生成禁止改动的空清单后，各例均返回 1 并指出 `R1.1` 对应字段的变化。桌面复核函数与 CLI 结论一致，旧图、新图和旧清单摘要均未变。这组结果只覆盖上述样例。可查[基准计算与清单核对](../pinproof/intent.py)和[相关回归测试](../tests/test_identity_and_bom.py)。

## 三种器件属性分别核对

| 图纸字段 | 清单 `field` | `verify` 对照表可选键 | 合成迁移样例的变化 |
| --- | --- | --- | --- |
| `Supplier Part` 供应商料号 | `part` | `lcsc` | C100 → C200 |
| `Manufacturer Part` 厂商型号 | `mpn` | `mpn` | RS100 → RS200 |
| `Value` 元件值 | `value` | 不支持 | 1k → 10k |

供应商料号为空时依然留空，厂商型号独立检查。即使料号不变，型号变化也需要复核。厂商名称 `Manufacturer` 不在核对范围内。

[读取器](../pinproof/reader.py)逐字段优先取挂在元件上的 `ATTR`，其次取 `COMPONENT.attrs`，最后才查库默认值。实例中明确写入 `""` 会覆盖库值，属性是否显示在图上不影响取值。有效的实例字段必须是字符串。出现冲突的同名关键属性或无法解释的数据类型时，程序会停止判定。

有非空 `Device` 引用时只查对应内嵌 `DEVICE` 的 `META.attributes`。若找不到该器件，不转借符号库的值。无器件引用时可查内嵌符号的默认属性。上述规则只补充表中三个字段，不把库中的位号或网名赋给实例。优先级可对照 [EasyEDA 官方查看器 collectAttrs](https://github.com/easyeda/easyeda-viewer/blob/6afb7258e8e46bd636240e8113a48a883f9488f8/src/core/model.ts#L95-L145)、[器件元数据](https://prodocs.lceda.cn/cn/format/primitives/device/meta/)和[图页属性](https://prodocs.lceda.cn/cn/format/primitives/sch_page/attr/)。

### 独立对照表的写法

以下为一只两脚器件的合成格式示例。实际对照表应覆盖工程全部引脚，用独立规范或编辑器导出数据填写。

```json
{
  "rows": [
    {"ref": "R1", "pins": [["1", "VIN"], ["2", "SENSE"]], "lcsc": "C100", "mpn": "RS100"}
  ]
}
```

[`verify`](../pinproof/reference.py) 只接受顶层非空 `rows`。每行必须有 `ref` 和非空 `pins`，每个引脚写作 `[脚号, 网名]`，均用非空字符串。可省略 `lcsc`、`mpn` 中任一项或两项，省略的属性不核对。提供时必须为非空字符串。未知键会被拒绝。表中相同网名代表同一组连接，图中同名却分成多组时需复核。

## 在报告中定位一个问题

- 清单报告顶部的非零计数可跳到「漏改」「意外改动」「预期改动」。点摘要或明细中的 ↘，优先定位首条相关变更，查看两版的图页、坐标和同网引脚。如该脚没有实际变更明细，链接定位到「逐脚记录」。点「↑ 回到摘要」返回页首。锚点只在本份 HTML 内有效。
- 同位号、同字段、前后值一致的多脚器件属性意外改动可合并展示。点合并项进入其中第一只脚。逐脚明细与 JSON 保留原记录，复核项数不能等同于独立故障数。
- 无名网按成员分组。两组无名双脚连接交叉换接、缺乏证据判断哪一端换脚时，普通差异会报告「连接重新配对」并列出四只脚。清单结果中的 `topology` 表示网名保持不变的引脚之间分组发生变化，展示前后成员。它不能作为清单输入字段。网名出现或消失也需要复核。

## 用两份公开工程复算

取固定版本的 [EasyEDA 查看器 H610 样本](https://github.com/easyeda/easyeda-viewer/tree/6afb7258e8e46bd636240e8113a48a883f9488f8/samples/H610-eprj3)及 [BREATH-555 样本](https://github.com/fxiosite/lceda-eprj-refactor/tree/d6847c0efcb373d6e94bea496f2301860864c42a/cases/T1-breath555/project)。样本由上游提供。保留原始换行、工程清单和配套 `sch`、`pcb` 目录。下列命令从可信的 RC2 源码根目录运行，请按实际位置替换样本目录。

```sh
python -m pinproof --version
python -I -S -B -X utf8 examples/verify_public_project.py "../H610-eprj3"
python -I -S -B -X utf8 examples/compare_board_groups.py "../H610-eprj3"
python -I -S -B -X utf8 examples/check_h610_metadata.py "../H610-eprj3"
python -I -S -B -X utf8 examples/verify_public_project.py "../T1-breath555/project"
python -I -S -B -X utf8 examples/compare_board_groups.py "../T1-breath555/project"
```

以上五次脚本复算均返回 0，读取前后输入摘要一致。可按输出的 `source_set_sha256` 核对样本。计算方法见[指纹与输入校验代码](../examples/verify_public_project.py)。

| 样本 | 输入集合 SHA-256 |
| --- | --- |
| H610 | `43ceaf23b987bd88871ed739da8fa10f3b5f5b3b3864338c151f9311514cc758` |
| BREATH-555 | `b37ade01b5fce4ff533fe9f1ccb40e0be3b666dd40ea8d506ad958e5464d04e0` |

### 页内核验

[`verify_public_project.py`](../examples/verify_public_project.py) 独立读取 PCB 的[焊盘网络分配](https://prodocs.lceda.cn/cn/format/primitives/footprint/pad_net/)，再按页核对原理图引脚成员。空网焊盘按逻辑脚隔离。图页没有明示网名、PCB 名以 `$` 开头时，仅核对连接分组。两份结果的 `scope` 都是 `page-local`，`cross_page_checked` 都为 `false`。

| 工程 | 一致页数 | 实体焊盘 | 原理图引脚 | 一致的页内分组 | 仅 PCB 有且未分配网络的逻辑脚 |
| --- | ---: | ---: | ---: | ---: | ---: |
| H610 | 34/34 | 6,529 | 6,503 | 2,483 | 26 |
| BREATH-555 | 1/1 | 128 | 125 | 43 | 0 |

### 跨页实验能说明什么

[`compare_board_groups.py`](../examples/compare_board_groups.py) 只在内存中切换两项假设，分别为是否按同名导线跨页合并、是否保留端口和电源标志。以原理图中存在的逻辑脚为范围，核对每组成员和可比网名。下表的「仅 PCB」「仅原理图」是两侧成员集合的差集数量。

| H610 假设 | 原理图组数 | 仅 PCB | 仅原理图 | 跨页组数 | 跨页组涉及引脚 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `page_local` 逐页，不含标志 | 2,483 | 534 | 1,177 | 0 | 0 |
| `same_wire_name` 同名跨页，不含标志 | 1,840 | 0 | 0 | 534 | 4,250 |
| `page_with_marks` 逐页，保留标志 | 2,483 | 534 | 1,177 | 0 | 0 |
| `shared_with_marks` 同名跨页，保留标志 | 1,840 | 0 | 0 | 534 | 4,250 |

H610 的两种同名跨页假设都与 PCB 的 1,840 组分配相符，5,091 个明示网名的脚没有名称冲突。两种假设得到相同结果，依旧无法确定端口作用域。单页 BREATH-555 保留标志时为 43 组，与 PCB 相符。移除标志后为 59 组，另有 52 个引脚的网名对不上。**不能据此在其他工程中忽略端口或强制跨页合并。**

该实验至少一种假设吻合即返回 0，均不吻合返回 1，无法判定返回 2。输出固定标明 `port_scope_inferred: false`。常规桌面和 CLI 不使用该实验来放行工程。以下常规命令检查同一份 H610 时，在 `P1 PCIEX16` 遇到未能确定跨页或层次作用域的网络端口，返回 2。

```sh
python -m pinproof inspect "../H610-eprj3/电脑主板-H610-PCB-完整版.eprj3"
```

### 真实属性与模拟改动分开看

[`check_h610_metadata.py`](../examples/check_h610_metadata.py) 仅接受上表的 H610 输入摘要。原样读取三个实例，EC116 可恢复库属性，LL1 和 YR112 保留显式空料号。

| 位号 | 元件值 | 供应商料号 | 厂商型号 |
| --- | --- | --- | --- |
| EC116 | 220nF | C16772 | CL05B224KO5NNNC |
| LL1 | 4.7uH/NC | 空字符串 | CBC3225T4R7MR |
| YR112 | 4.7kΩ/NC | 空字符串 | 0402WGF4701TCE |

随后在内存中逐次改变 EC116 引用器件的供应商料号、厂商型号和元件值默认值。每次均检出本页 8 个受影响位号，包含 EC116，连接分组保持不变，基准摘要改变。另一次仅在参考分组中拆出 `CPU1.K26`，得到仅 PCB 侧有 2 组、仅原理图侧有 1 组。以上变化由脚本模拟，原样本没有被改写，也不能据此断定样本存在缺陷。

这些检查覆盖原理图连接、指定属性和 PCB 记录的网络分配。实际铜连接、铺铜、电气规则和实物功能需要另行验证。

[返回使用说明](../README.md) · [Windows 桌面步骤](desktop.md)
