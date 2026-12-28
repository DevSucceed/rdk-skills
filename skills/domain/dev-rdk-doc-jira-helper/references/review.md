# 本地 HTML 复查页

发现一个问题、整理完一批文字或报告、读取飞书记录后，都提供一份可直接打开的本地网页。使用[模板](review.html)生成，无需启动服务。发给用户的是**生成文件**的绝对路径链接。模板本身不含数据。页面不连接 Jira，不自动加载外部资源。

## 生成页面

在用户项目里新建 `work/<批次>/`，以 `CLI` 表示技能目录内 `scripts/rdk_jira.py` 的绝对路径。先生成离线页，用户要求联网时查重并提供最新版。用同一批次的原文件和原选择继续，勿覆盖此前的人工审核版本。

```text
python -B "CLI" preview "work/批次/findings.json" --out "work/批次/preview-01.html"
python -B "CLI" check "work/批次/findings.json" --no-prompt --out "work/批次/review-01.html"
```

- 输入在当前项目 `work/` 下时，省略 `--out` 会在输入文件旁生成递增编号的 HTML。其他目录要显式指定输出文件。Markdown 可另存，但必须给用户一份 HTML。
- 在线版显示账号、站点和查重结果。助手从本次 `check` 的终端输出保留检查码，网页不包含令牌、内部提交载荷或检查码。
- 附件展示原文件名、大小和拟上传名称。页面与输入文件同目录时，可点击相对链接查看已核准的本地图片。移动时保留目录结构，禁止把整批资料发布到外部。
- 若无可入单记录，让 `findings.json` 为 `[]`，同时为 `preview` 提供含非空 `excluded` 的 `--notes`。只生成复查页，空批次无法查重或提交。

## 补充证据与排除项

需要出处、复现依据、比对链接或排除原因时，另存本地 `notes.json`。`drafts` 使用**分组后的草稿编号**，仅列选中的编号。分组或选择变化后核对映射。

```json
{
  "drafts": {
    "1": {
      "source": "体验报告第 2、3 条",
      "evidence": "同一页面且影响相同，合并提交。",
      "links": {"参考章节": "https://docs.example.invalid/reference"}
    }
  },
  "excluded": ["第 4 条缺少页面和手册版本。"]
}
```

在线阶段可在对应编号下增加 `"related": {"MANUAL-7": "同章节旧单，已核对差异。"}`，仅填实际查到的相关单。以上均为虚构示例。备注只出现在本机。如果需要改变工单内容，编辑 `findings.json` 后重新查重和确认。

```text
python -B "CLI" check "work/批次/findings.json" --no-prompt --notes "work/批次/notes.json" --out "work/批次/review-02.html"
```

## 人工复查与回读

1. 用户可按标题、版本、编号或复查状态筛选，逐条选择通过、需修改或暂缓，填写修改意见。复制、导出和打印包含全部草稿。标记只保存在当前窗口内存中，关闭或刷新前请复制或导出。
2. 标记及导出文件都不能授权提交。用户可在聊天中直接确认已审编号，不必上传意见文件。内容变化后另存新页面重新审核。只确认部分时使用相同 `--only` 选择查重和提交。
3. 新单用 `verify` 回读，有本地回执的编号才能核对。回读不一致时保留回执并检查 Jira，禁止重建。

```text
python -B "CLI" verify "work/批次/findings.json" --no-prompt --only 1 --out "work/批次/verified-01.html"
```
