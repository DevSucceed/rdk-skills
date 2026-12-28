# RDK 文档 Jira 提单助手

把 RDK 手册问题、Word 报告或飞书反馈整理成本地 HTML 复查页。你可以先离线看草稿，再连接 Jira 查重，最后只提交确认过的 MANUAL Bug。

## 先看草稿

在自己的工作项目中附上报告或粘贴问题描述，按下面的示例调用技能。

> 请用 $dev-rdk-doc-jira-helper 整理这份 RDK 手册反馈，保留原编号，合并重复问题。先给我本地 HTML 复查页，暂不联网或提交。

打开复查页，逐条核对标题、页面、现象、期望、版本和附件。网页上的标记和批注只用于复查。需要提单时，先让助手联网查重，再在对话里确认最新版草稿的编号和附件。提交后，助手会回读 Jira 并列出工单链接和核对结果。

## 首次使用

- 克隆或同步仓库后，保留完整的 `dev-rdk-doc-jira-helper/` 目录，包括脚本、模板和测试。若助手未识别技能名，可直接指定本地 [SKILL.md](SKILL.md) 的路径。
- 准备 Python 3.10 或更高版本。离线整理无需 Jira 令牌。在线读取飞书记录需要已登录的 `lark-cli`。
- 首次连接请看[配置 Jira 和创建个人访问令牌](references/connection.md)。Windows 用户可双击本地的 [connect-jira.cmd](scripts/connect-jira.cmd)。令牌只粘贴到本机隐藏输入框，请勿发送到聊天中。
- 真实报告、截图、[复查页和批注](references/review.md)及回执请保存在自己的项目中，避免提交到技能仓库。

## 离线自检

在本 README 所在目录打开终端，按系统选择一条命令。自检使用模拟数据，无需连接 Jira 或飞书。

| 系统 | 命令 |
| --- | --- |
| Windows PowerShell | `python -I -B scripts/selfcheck.py` |
| macOS / Linux | `bash scripts/selfcheck.sh` |

看到 `PASS dev-rdk-doc-jira-helper (offline)` 表示自检通过。
