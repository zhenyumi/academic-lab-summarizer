# Academic Lab Summarizer

[English](README.md)

从实验室官网或 PI 的机构主页出发，调查一个已知课题组。报告区分 PI 在读博、博士后等阶段的工作与当前团队的成果，列出成员、研究方法、经费、招聘信息、来源和待核实的问题。

## 让 Agent 开始调查

把[完整的 skill 目录](academic-lab-summarizer/)交给 Agent，替换下面的官网链接即可。

```text
请阅读 academic-lab-summarizer/SKILL.md，调查 <官网链接>。
区分 PI 建组前的经历和当前团队主导的工作。
核实招聘与经费，附上证据来源，指出哪些信息还不能确认。
```

Agent 负责访问公开来源，本地脚本负责检查记录并生成 Markdown、HTML 和历史报告索引。每个课题组的工作文件都放在仓库之外。调查范围限定为单个课题组，不收集申请人资料，也不做跨组排名。

## 隐私

调查仅使用目标课题组的公开信息。Agent 不得自行使用你的姓名、邮箱、单位、简历、偏好、聊天记录或已登录账号，也不会代你联系他人、投递申请或发布报告。要求身份信息、需要登录或无法隔离私人上下文的渠道一律跳过。

联网前由 Agent 检查请求。本地脚本会拦截常见的个人资料字段、含邮箱的查询及带凭据的链接。脚本无法识别自由文本里每个人的身份，也不能控制外部工具。具体规则见[隐私说明](academic-lab-summarizer/SKILL.md#privacy-before-every-request)。

## 离线试跑

在仓库根目录运行以下命令。示例数据全部虚构，运行结束后会打印报告和索引的路径。

```bash
workspace=$(mktemp -d)
out="$workspace/lab_summaries/example-lab-001"
cli="academic-lab-summarizer/scripts/build_dossier.py"
python3 "$cli" "$out" --example
```

## 查阅调查流程

从[主流程](academic-lab-summarizer/SKILL.md)开始，按需查阅[输入格式和出错处理](academic-lab-summarizer/references/input.md)及[各学科指南](academic-lab-summarizer/references/disciplines/index.md)。三个内部模块共用同一个入口，请保留完整目录。

| 阶段 | 重点核实 |
|---|---|
| [网站证据](academic-lab-summarizer/modules/site/guide.md) | PI 身份、导师关系、任职时间、招聘公告与截止日期 |
| [论文与经费](academic-lab-summarizer/modules/publications/guide.md) | 署名、最早版本、项目分工、检索覆盖范围和资助状态 |
| [报告综合](academic-lab-summarizer/modules/synthesis/guide.md) | 研究主题及其引用、存疑结论、信息缺口和最终报告 |

按证据选择调查路径。信息不全时逐项补证，遇到新线索可增加专题。调查以可核验的问题为单位，不限定论文阅读量。用 `--check` 在临时目录试跑，获取一条可选的核查建议。按作者检索与查询单篇论文分开记录。构建通过只说明记录一致，证据是否支持结论仍需核实。主题用 `--prepare-review`，开放发现和论文解读用 `--prepare-dossier-review`。详见[复核与续跑](academic-lab-summarizer/references/review.md)。输入可指定 `report_language` 为 `zh`。

从简短索引选择报告版本，先看首页要点，再进入对应专题。引用可跳转到证据并返回原处。论文目录分别列出单篇入口、版本和核实过的配套资源。

从关键原文核对报告中保留的事实，再从最短结论回查原文。升级后若提示复核依据变化，先核实相关判断再更新标记。证据或复核发生变化时完整重建。仅在末尾补充编辑说明时使用 `--finalize-only`。最后执行 `python3 "$cli" "$out" --export-reader`，生成独立阅读页和经解压校验的 ZIP。可加 `--history` 保留同组可验证的历史版本。继续调查仍需原私有工作区，勿分享完整工作区或跨组索引。

从四个 skill 的旧版迁移时，只需使用上面的单个目录。已生成的报告包仍可阅读。若要重新发布旧工作区的报告，请先用原始记录重新构建，更新审计结果。

运行 `python3 -m unittest discover -s tests -v` 可执行离线测试。

[MIT 许可证](LICENSE)
