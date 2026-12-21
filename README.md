# DevSucceed / rdk-skills

> **团队内部同频同权 · RDK Skills 独立资产仓**（私有仓，所有团队成员统一 `Write` 权限）

本仓专门承接团队全部 `dev-*` Skills 资产、模板与实机评测集，沿用统一的无侵入 CLI 校验与 PR 双轨评审流程。

## 目录结构
- `skills/core/`：全员常驻核心路由与团队级 Skill（总计 `always_link <= 7`，如 `dev-rdk-router`、`dev-progress-tracker`）
- `skills/domain/`：按场景按需加载的垂类 Skill（排障 / 烧录 / Model Zoo / 社区支持等）
- `skills/_template/`：新 Skill 标准模板
- `evals/`：实机 / Prompt 评测用例与回归基线
- `release-manifest.yaml`：经双 Owner 终审可对外释放至 `D-Robotics` 的白名单清单

## 提交流程（零侵入 · 严禁直推 main）
1. 基于 `skills/_template/SKILL.md` 新建 `dev-<name>/SKILL.md`（≤500 行，无敏感信息/内网 IP/个人路径）。
2. 本地执行 `npm run check`（PII + 密钥硬防火墙 + 命名与行数检查）。
3. 通过 `teamsync submit --repo ~/.ai-team/rdk-skills` 或标准分支提 PR，由技术守门人（非作者）二轮校验合入 `main`。
4. 每日 03:00（或随时执行 `teamsync pull`）自动只读同步并刷新各成员本机 `dev-*` 软链。
