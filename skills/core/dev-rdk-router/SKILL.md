---
name: dev-rdk-router
description: "DevSucceed 团队 RDK 能力精简路由入口：按场景按需加载设备排障、Model Zoo、文档与零回传知识库检索能力，避免全量加载浪费上下文。"
owner: "@DevSucceed"
scope: l2-internal
always_link: true
last_verified: "2026-12-21"
---

# RDK 团队能力精简路由（Lean Router）

收到与 D-Robotics RDK 硬件、文档、Model Zoo 或技术支持相关的任务时，按以下路由顺序按需加载，不提前展开无关说明：

1. **查官方手册 / 兄弟团队排障库 / 已有 Skills**：优先调用零回传只读 `rdk-knowledge` MCP（`search_docs` / `get_page` / `search_skills` / `get_skill`；本地离线包由 `teamsync pull` 每日从 `rdk.d-robotics.cc` 校验同步）。
2. **查团队 SOP / 历史排查分片**：读取 `~/.ai-team/devsucceed/sop/` 与 `~/.ai-team/devsucceed/inbox/`。
3. **涉及客户真实问题或实机验证**：遵循 `3.2 全渠道技术支持 × HIL 闭环` 流程，先查证再回复，不编造未验证命令。
4. **形成新通用踩坑结论**：使用 `node ~/.ai-team/devsucceed/scripts/teamsync.mjs submit --topic <slug> --text "<脱敏结论>"` 一键过隐私体检并提 PR。
