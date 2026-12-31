# Academic Lab Summarizer

[English](README.md)

从实验室主页或 PI 公开履历出发，调查一个已知研究组。报告分开呈现 PI 过往经历、现组成果和合作贡献，列出招聘与经费证据，最后整理仍需向团队核实的问题。

## 先运行虚构示例

在仓库根目录运行以下命令。需要 Bash 和 Python 3.9 及以上版本，只依赖标准库。示例全程离线，首次运行需要一个空目录。命令会打印 HTML、Markdown 和索引路径。

```bash
workspace=$(mktemp -d)
out="$workspace/lab_summaries/example-lab-001"
python3 academic-lab-summarizer/scripts/build_dossier.py "$out" --example
```

## 安装和调用

根据客户端选择一条安装命令。默认全局安装，可追加 `--project /path/to/project` 安装到项目。单独运行 `--validate` 检查四个技能的定义，使用 `--update` 更新安装。Windows 可用 Git Bash 或 WSL。

```bash
bash install-codex.sh
# 其他客户端
# bash install-claude.sh
# bash install-opencode.sh
# bash install-openclaw.sh
```

在支持的客户端里，向 Agent 提供实验室主页或 PI 的官方简介链接。

```text
/academic-lab-summarizer <实验室主页或PI简介网址>
```

实际调查需要 Agent 访问公开网页和学术数据库，核对身份、摘录来源并标注证据。Python 脚本离线处理已有记录。导师关系、在招职位、项目经费都要有对应来源才能确认。

## 怎样读报告

| 关心的问题 | 报告中的依据 |
|---|---|
| PI 以前在哪里做研究？ | 博士、博后、曾任职机构、所在实验室、已证实的导师、重叠任职和历史成果。共同署名不足以确认师承。 |
| 现组实际做了什么？ | 分别检查作者身份、最早版本、研究阶段和团队贡献。团队参与但 PI 未署名的已核实工作单列。年度主题只统计可归属的现组论文。 |
| 加入后能学到什么？ | 区分组内技术、平台服务、合作者完成的工作和待核实的提及。校友去向仅覆盖有记录的人。 |
| 现在有职位吗？ | 分岗位核对公告日期、截止日期、最近核验、后续关闭通知、申请方式和自筹经费条件。混合语言和无日期的通知需要复核原文。 |
| 经费能否支持招聘？ | 列出项目起止时间、PI 角色、状态和冲突。论文致谢与机构支持无法单独证明有招聘预算。 |

[学科目录](academic-lab-summarizer/references/disciplines/index.md)提供一份通用指南和八份专业指南。跨学科项目可以组合选用，并记录理由和版本。PubMed 和 bioRxiv 的检索策略由独立的 `biomedical_relevant` 字段控制。

## 工作流程

| 模块 | 职责 |
|---|---|
| [academic-lab-summarizer](academic-lab-summarizer/usage-guide.md) | 选读学科指南、检查各步结果、打包并索引报告 |
| [lab-site-evidence-extraction](lab-site-evidence-extraction/references/lab-site-evidence-contract.md) | 记录网页上下文、来源、时间、人员和招募信息 |
| [lab-publication-profile](lab-publication-profile/references/publication-profile-contract.md) | 保存原始检索记录、合并论文版本、判断归属、审计覆盖度，另附[经费来源说明](lab-publication-profile/references/sources/funding/README.md) |
| [lab-profile-synthesis](lab-profile-synthesis/references/lab-profile-synthesis-contract.md) | 汇总履历、研究轨迹和证据缺口，生成报告 |

对已收集的资料，按[输入约定](academic-lab-summarizer/references/academic-lab-summarizer-contract.md)把文件放到仓库外的私有目录 `<workspace>/lab_summaries/<lab_id>/`，将 `out` 设为该路径。建议显式设置 `as_of`，方便复现时效判断。

```bash
python3 academic-lab-summarizer/scripts/build_dossier.py "$out"
# 人工精修并更新受影响的审计后，只复核和打包
python3 academic-lab-summarizer/scripts/build_dossier.py "$out" --finalize-only
```

完整构建会先在临时副本中校验，将被替换的旧输出备份到 `review-backups/`。人工复核过的论文条目标记 `reviewed: true`。仅打包时沿用已有的 Markdown 和审计文件，所以人工修改需要同步维护结构化数据、正文与审计结果。

打开 `reports/index.html` 查看各次报告。新组可以生成证据有限的 `partial` 报告。遇到空结果，先核对该来源是否检索成功。评估标签描述资料覆盖度。本工作流只处理单个已知研究组，不做实验室发现、个人匹配或多组排名。

**隐私**　仓库中仅使用虚构示例。调查资料、原始证据、生成报告、备份和凭据应保存在仓库外。报告包附带来源记录，可能含公开联系方式，分享前请检查内容。

## 验证

```bash
python3 -m unittest discover -s tests -v
python3 lab-site-evidence-extraction/scripts/validate_lab_site_artifacts.py --examples
python3 lab-publication-profile/scripts/validate_publication_profile_artifacts.py --examples
python3 lab-profile-synthesis/scripts/validate_lab_summary_artifacts.py --examples
python3 academic-lab-summarizer/scripts/validate_lab_summary_manifest.py --examples
python3 academic-lab-summarizer/scripts/smoke_report_outputs.py
python3 academic-lab-summarizer/scripts/check_migration_policy.py
```

## 许可

[MIT](LICENSE)
