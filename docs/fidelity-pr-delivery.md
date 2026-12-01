# 保真工程交付 PR 说明

2026-12-01，用户在审阅七成工程交付后明确授权“创建PR并推送”。本次向已有 fork `xiaosen-017/CHI` 推送独立分支 `feat/verified-fidelity-phase5`，目标为上游 `hhh-www123/CHI:main`，不修改共享 fidelity 分支、不合并PR。

分支继承 `9151d98b15dfcd47c87d6a87b69ff39650fe43b2`，因此对 main 的PR同时包含原 fidelity 的四个新增文件提交及本轮增量。`backend/candidate_api.py` 保持原生产排序；正式 A–D、Prompt、任务和冻结分析链没有修改。

## 审阅入口

- `fidelity-phase6-report.md`：本轮改动、可报告结论、实际测试、布局过渡抖动与限制。
- `fidelity-70-checklist.md`：七成工程工作包口径；不将百分比当研究效果。
- `fidelity-study-alignment.md`：中期A/B/C、正式共享历史A–D及独立机制对照的区别。
- `verification/phase6/matrix/`：完整36 episode、420方法轮次的非正式 fixture、逐轮 before/after、授权、Diff 和断言；重复运行摘要见 `verification/phase6/reproducibility.json`。
- `verification/phase6/browser/`：真实Chrome稳定态与过渡帧布局、输入保留、导入边界检查及截图。
- `verification/phase5/` 与 `verification/phase6/logs/`：原始验收与调试记录，含已知失败；生成证据通过 `.gitattributes` 标为 linguist-generated，原文件完整保留供复核。

## 验证范围

前一阶段真实执行：构建通过；扩展单测45项、TS证据导入10项、浏览器8组、独立指标75项通过；A–D合同fixture24 episode/120轮通过。后端328项中仍有原有Windows权限断言失败；研究资产检查仍因冻结哈希过期/缺少Rscript不就绪。桌面稳定态所测非目标几何为0px，但过渡帧仍捕捉到249px抖动。

这些是固定任务与故障注入机制结果。没有真实模型pilot、人工语义双标或用户研究，不能声称语义能力、排序质量或用户体验提高。48次拒绝后的100%完成依赖固定oracle修复，首次完成率为77.14%。

原始实验在未提交工作树中生成，因此记录基线HEAD、dirty=true和生成时实现源码哈希。提交阶段不改实验元数据；不能把Git提交动作说成重新执行模型/实验。

运行方法见报告和README；新增快速入口为 `pnpm test:fidelity`。完整多轮CLI为 `python -m evaluation.run_fidelity_matrix --out <不存在的新目录>`，可加 `--quick`。本次推送阶段只做完整性、提交范围与快速回归检查，不重复付费或正式实验。
