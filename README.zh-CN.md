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

调查仅使用目标课题组的公开信息。Agent 不得自行使用你的姓名、邮箱、单位、简历、偏好、聊天记录或已登录账号，也不会代你联系他人、投递申请或发布报告。需要身份信息的来源默认跳过，改查其他公开来源。只有你在本次任务中明确授权某项信息用于指定服务和用途时，才可在该范围内使用。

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

用 `--check` 在临时目录中试跑。新组可能只有部分信息，解读空结果前要核对检索日志。首次调整研究主题时，用 `--prepare-review` 创建可编辑的复核文件。证据或主题有变化时重新构建。仅修改已有报告的说明文字时，才使用 `--finalize-only`。

从四个 skill 的旧版迁移时，只需使用上面的单个目录。已生成的报告包仍可阅读。若要重新发布旧工作区的报告，请先用原始记录重新构建，更新审计结果。

运行 `python3 -m unittest discover -s tests -v` 可执行离线测试。

[MIT 许可证](LICENSE)
