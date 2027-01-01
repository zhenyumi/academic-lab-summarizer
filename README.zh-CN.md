# Academic Lab Summarizer V5.1

[English](README.md)

把[完整目录](academic-lab-summarizer/)和实验室官网交给模型。可以调查一个课题组，也可以只问一个问题，例如“哪些工作在 PI 独立建组前已经开始？新团队后来补做了什么？”。

模型查阅证据、撰写全文并审稿。Python 离线检查来源、版本、日期和引用，把同一份稿件导出为 Markdown 与 HTML。脚本能核对引用指向哪一条记录，原文是否支持结论仍需作者判断。

## 离线试读

在仓库根目录使用 Python 3.11 或更新版本，只需标准库。示例读取虚构记录和[已有稿件](academic-lab-summarizer/examples/draft.sample.md)。

~~~sh
workspace=$(mktemp -d)
out="$workspace/lab_summaries/example-lab-001"
cli="academic-lab-summarizer/scripts/build_dossier.py"
python3 "$cli" "$out" --example
python3 "$cli" "$out" --check
python3 "$cli" "$out" --export-reader
python3 -m unittest discover -s tests
~~~

## 调查一个课题组

按[工作流程](academic-lab-summarizer/SKILL.md)收集[公开证据](academic-lab-summarizer/references/input.md)，结合[阅读要点](academic-lab-summarizer/references/review.md)判断归属和适用范围。每次查询前检查[访问权限](academic-lab-summarizer/references/access.md)。只用调查对象的公开信息，不使用申请者的身份或求职材料，不联系任何人。

在仓库外的私人目录运行 `--check` 获取可用引用和证据标记。撰写 `draft.md` 后，只传实验室目录运行脚本，生成快照。用私有的 `bindings.json` 逐处对照正文与原文摘录。同一段内的不同引文可以分别核对。检查无引文的文字是否引入了新事实。即使所有摘录都已引用，也要回看原文，查找可能改变结论的遗漏。

通读全文，修改后重新构建。只交付阅读目录中的所需文件。复制文件时核对 `--export-reader` 打印的 SHA-256。加 `--history` 可导出同一实验室的历史快照。V4.1 及更早版本的报告可以保留，重新调查时请在新目录中复核原始资料。

[MIT 许可](LICENSE)
