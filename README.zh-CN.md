# Academic Lab Summarizer Agent Skills 学术实验室尽调技能包

一套面向 AI 编程代理的 **Evidence-First（证据优先）** 单个 PI 实验室深度调研技能包，适合 Postdoc、PhD 申请者及科研人员在套磁或申请前，系统评估目标实验室的研究方向、近年产出、经费与招聘能力、团队生态及开放岗位信号。

[English version](README.md)

## 核心定位与解决的问题

在调研一个目标 PI 实验室时，最关键的决策信息往往不能靠官网几句话去猜：

1. **实验室当前真正的主线方向是什么？**（区分 PI 作为末位/通讯作者主导的产出、近 1–2 年预印本，与挂名合作或多年未更新的官网介绍。）
2. **实验室常用的模式生物与技术栈是什么？**（如小鼠/斑马鱼/人类队列、电生理、双光子成像、单细胞转录组、计算建模等。）
3. **实验室是否有持续的经费与招人能力？**（全球范围检索在研 Grant、历史基金延续性、研究所核心资助/启动经费、基金会及产业合作。）
4. **招聘信号与组内培养生态如何？**（严格区分明确开放的 Postdoc/PhD 岗位与泛泛的 `"Join us"` 宣传语，并汇总成员规模与 Alumni 去向。）

所有结论均强制追溯至原始证据（`[site:N]`、`[pub:N]`），将身份存疑的文献隔离在研究总结之外，并显式呈现信息缺口而非编造结论。

## 架构与技能分工

| 技能 | 核心职责 |
|---|---|
| `academic-lab-summarizer` | 轻量编排入口，串联三阶段工作流、强制执行审计与契约校验，并更新全局 `reports/index.html` 索引看板。 |
| `lab-site-evidence-extraction` | 从实验室官网及可选 `extra_urls` 提取结构化证据（研究方向、PI 信息、当前成员、`alumni`、`funding_signal`、论文引用、招聘信号）。支持**论文优先降级模式（Publication-First Degraded Mode）**，官网极简或为 JS 动态页面时不再硬阻断下游流程。 |
| `lab-publication-profile` | 按文档驱动方式调用 API 进行分层检索：**Tier 0**（官网论文页）→ **Tier 1**（OpenAlex、Semantic Scholar；当 `biomedical_relevant: true` 时强制包含 PubMed，并主动检索 bioRxiv 预印本）→ **Tier 2**（Crossref、medRxiv、arXiv）。支持跨源 DOI/标题去重、预印本与正式发表关联、领域无关主题聚类、PI 末位作者轨迹统计，以及可选的全球基金检索（`funding_records.jsonl`）。 |
| `lab-profile-synthesis` | 产出保守的 `position_signals.json`（含专门的 `postdoc_position_signal`）、六维 `lab_summary_assessment.json`、增强版 `lab_profile.json`（方法与模式生物、团队与 Alumni、末位作者年度趋势、在研/历史/非基金资助汇总）、`report.md` 及交互式 `report.html`。 |

## 全球经费与资源检索支持

`lab-publication-profile/references/sources/funding/` 覆盖全球范围的**在研基金**、**历史基金**与**非传统基金资源**：

- **公开基金直连 API**：美国 **NIH RePORTER**（NINDS / NIMH / NIA / NIDA / BRAIN Initiative，R01/U01/R35/K99 等在研与历史项目）、美国 **NSF Awards**、欧盟 **CORDIS / OpenAIRE**（ERC Starting/Consolidator/Advanced/Synergy、Horizon Europe、MSCA）、英国 **UKRI Gateway to Research**（MRC / BBSRC / EPSRC）。
- **区域与各国数据库指引**：Wellcome Trust、瑞士 SNSF、德国 DFG GEPRIS、加拿大 CIHR/NSERC、澳大利亚 NHMRC/ARC、日本 JSPS/KAKEN、中国 NSFC 及法国 ANR。
- **零成本全球基线**：利用论文检索阶段的 OpenAlex `grants[]`、PubMed `<GrantList>` 与 Crossref `funder[]`，自动汇集全球 PI 的历史与近期论文致谢基金。
- **非基金资助与科研资源**：院所固定经费（HHMI、Max Planck、Allen Institute、Janelia、Francis Crick、RIKEN、NIH Intramural）、新 PI 启动经费与讲席教授头衔、私营基金会（Simons/SFARI、CZI、Kavli、BBRF、MJFF）、药企/Biotech 合作项目及博士后 Fellowship 依托资格。

## 环境要求

- **Python 3.9+**（所有随包运行器、审计、校验和 HTML 生成脚本均仅依赖 Python 标准库）。
- 支持以下 AI 编程代理之一：
  - [Claude Code](https://claude.ai)
  - [Codex CLI](https://github.com/openai/codex)
  - [OpenCode](https://opencode.ai)
  - [OpenClaw](https://clawhub.ai)

## 安装方式

克隆仓库后运行对应平台的安装脚本：

```bash
git clone https://github.com/zhenyumi/academic-lab-summarizer.git
cd academic-lab-summarizer

./install-claude.sh      # Claude Code (~/.claude/skills)
./install-codex.sh       # Codex CLI
./install-opencode.sh    # OpenCode
./install-openclaw.sh    # OpenClaw
```

常用参数（四个安装脚本通用）：

- `--project /path/to/project` — 安装到指定项目目录而非全局目录
- `--categories "skill1,skill2"` — 仅安装指定技能
- `--update` — 仅更新有变动的技能
- `--validate` / `--list` / `--dry-run` / `--verbose` / `--force` / `--uninstall`

> **平台提示：** 安装脚本为 Bash 脚本（支持 macOS、Linux，以及 Windows 下的 Git Bash / WSL），请勿使用 `sh` 或 `zsh` 直接执行。

## 使用方法

推荐在代理中直接调用完整工作流：

```text
/academic-lab-summarizer https://example.edu/doe-lab
```

也可以单独调用某一阶段技能：

```text
/lab-site-evidence-extraction https://example.edu/doe-lab
/lab-publication-profile "Jane Doe, Example University"
/lab-profile-synthesis lab_summaries/example-lab-001
```

常用提问示例：

```text
"从 Postdoc 申请评估角度调研 <PI 姓名>（<机构>，<lab-url>）的实验室，包含 PubMed 与 bioRxiv 预印本、在研与历史基金、团队/Alumni 及招聘信号。"
"使用 OpenAlex、Semantic Scholar、PubMed、bioRxiv 以及 NIH/ERC/UKRI 基金数据，为 <PI 姓名> 生成可追溯的实验室画像。"
"核查 <lab-url> 是否存在明确开放的 Postdoc 或 PhD 岗位，并与泛泛的 join-us 文案区分开。"
```

## 产物结构与报告特性

每次运行会在 `lab_summaries/<lab_id>/` 写出中间证据与分析产物，并在 `reports/lab-summaries/<task_id>/` 生成最终报告包：

```text
lab_summaries/<lab_id>/
  lab_summary_input.json
  lab_site_plan.json / lab_pages.jsonl / lab_site_evidence.jsonl / lab_site_audit.json
  publication_search_plan.json / publication_candidates.jsonl / publications.curated.json
  publication_evidence.jsonl / publication_audit.json / research_theme_profile.json
  funding_records.jsonl              # 可选：全球在研/历史/非基金资助记录
  position_signals.json / lab_summary_assessment.json / lab_profile.json
  report.md / lab_summary_audit.json / lab_summary_manifest.json

reports/lab-summaries/<task_id>/
  report.html                        # 主交互式 HTML 尽调报告
  report.md                          # 对应 Markdown 报告
  report_manifest.json               # 供 reports/index.html 索引汇总
  assets/
  artifacts/
```

交互式 `report.html` 提供：

- **固定章节导航栏**：随滚动高亮（`Themes`、`Publications`、`Positions`、`Methods`、`Funding`、`Team`、`Assessment`、`Report`、`Audits`、`Sources`）
- **可点击证据引用**：点击 `[site:N]` / `[pub:N]` 自动展开证据抽屉并跳转高亮，附带浮动返回按钮
- **精选近期代表作**：近 3–5 年跨主题精选 3–6 篇，高亮 PI 姓名，提供四段式拆解并显式标注 `Full Text` / `Abstract` / `Metadata Only` 证据级别
- **技术栈与经费专题区**：独立呈现模式生物与核心技术标签、在研/历史/非基金资助分类、以及 PI 末位作者年度产出与团队/Alumni 概览
- **多实验室汇总索引**（`reports/index.html`）：在同一次工作区中横向展示各已调研实验室的评估等级、Postdoc 信号、在研基金数与末位作者论文数

> **运行机制说明：** 随包模板脚本为纯标准库确定性基线，本身不发起隐藏网络请求；实际调研时，代理会执行官网提取，并依照 `references/sources/` 文档通过 `curl` 检索论文与基金 API。

## 本地校验

```bash
python3 -m unittest discover -s tests -v
python3 lab-site-evidence-extraction/scripts/validate_lab_site_artifacts.py --examples
python3 lab-publication-profile/scripts/validate_publication_profile_artifacts.py --examples
python3 lab-profile-synthesis/scripts/validate_lab_summary_artifacts.py --examples
python3 academic-lab-summarizer/scripts/validate_lab_summary_manifest.py --examples
python3 academic-lab-summarizer/scripts/smoke_report_outputs.py
python3 academic-lab-summarizer/scripts/check_migration_policy.py
```

## 许可证

MIT License。详见 [LICENSE](LICENSE)。
