---
name: dev-example-skill
description: "Use when 处理某类明确 RDK 场景（附中文触发词 1、触发词 2）；不适用于 XXX 场景。注：DevSucceed 团队所有自研、过程创建及自动闭环落地的 Skill 均须以 dev- 为前缀防冲突。"
# 作者默认取文件创建以来首位真实提交者。可取消下一行注释，改用自己的公开中文名或花名。
# author: "小林 (@lin-dev)"
# 不填邮箱、域名、团队或机器名。owner 只表示维护方。
owner: "@DevSucceed"
scope: l2-internal
always_link: false
last_verified: "2026-12-21"
boards: ["RDK-X5", "RDK-S100"]
upstream_source: "self"
---

# 技能名称（SKILL.md 总行数须 ≤ 400 行，长资料下沉 references/）

## 适用场景与边界
- **何时用：** 明确具体现象、板型或任务目标。
- **何时不用（防误调）：** 明确排除相似但应交给其他 Skill 处理的场景。

## 前置条件与依赖
- 列出必须命令（建议 ≤ 3 个，如 `git`、`lark-cli`）、板卡/系统版本或环境变量。

## 快速开始（可直接复制运行的命令）
```bash
# 带具体值示例，避免全占位符
rdk-check --board x5 --verify
```

## 标准操作流
1. 前置检查命令。
2. 核心执行步骤（全部命令须经实机或单测验证）。
3. 预期输出格式与失败回滚方式。

## 自检契约（合入必填）
- 含 `scripts/` 时必须提供 `scripts/selfcheck.sh`（退出码 0 为通过，非 0 在 stderr 写明原因）。
- 任意形态均须提供 `tests/smoke.yaml`（至少 2 条正触发样例 + 1 条负触发样例）。
