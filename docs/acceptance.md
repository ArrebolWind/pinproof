# 目标验收表

| 目标 | 可验证标准 | 初始状态 |
| --- | --- | --- |
| 只读 | 源文件在运行前后逐字节一致 | 待验证 |
| 原生接入 | 直接解析文件夹式 .eprj3 和 .esch2，不要求另填网表 | 待验证 |
| 独立校对 | 对照同一图纸经 EDA 保存、关闭重开后回读的 16 个引脚、6 个网络 | 待验证 |
| 设计变更 | 发现 LED 极性对换、支路断开、标签误并 | 待验证 |
| 别名 | 网络仅改名，可按策略放行或拦截 | 待验证 |
| 失败边界 | 不支持的图元或数据损坏返回失败，不输出通过结论 | 待验证 |
| 可复现交付 | 至少 3 项独立可复现案例，命令行和离线报告 | 待验证 |

## 来源

* [官方文件格式文档](https://github.com/easyeda/easyeda-client-cli/blob/main/easyeda-format.md)
* [官方活动说明](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)
* [官方立项说明](https://oshwhub.com/article/article_lmecuseu)
