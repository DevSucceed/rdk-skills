import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const guide = readFileSync(new URL('../skills/core/dev-progress-tracker/SKILL.md', import.meta.url), 'utf8');
const start = guide.indexOf('## 模式五配套命令');
const contract = start < 0 ? '' : guide.slice(start);

// Treat the guide as text only. Never spawn a process or open a snapshot or ledger.
const entry = 'node scripts/progress-tracker.mjs ';
const daily = entry + 'daily-sync --input <snapshot> --member <member> --date <YYYY-MM-DD>';
const ledger = entry + 'feishu-42 --input <ledger> --member <member> --batch-id <batch> --mode delivery';
function templatesMatch(text) {
  const lines = text.split('\n').filter(line => line.startsWith(entry));
  const expected = [
    daily + ' --dry-run',
    ledger + ' --dry-run',
    daily + ' --apply --confirm <日报本次预览值>',
    ledger + ' --apply --confirm <表格本次预览值>',
  ];
  return lines.length === expected.length && expected.every((line, i) => lines[i] === line) &&
    text.indexOf(lines[1]) < text.indexOf('仅在本人逐项确认') &&
    text.indexOf('仅在本人逐项确认') < text.indexOf(lines[2]);
}

test('Ops templates pin distinct inputs, scopes, delivery mode and per-route approval', () => {
  assert.ok(templatesMatch(contract));
  for (const [from, to] of [
    [' --member <member>', ''], [' --mode delivery', ''], ['--dry-run', '--apply'],
    ['<表格本次预览值>', '<日报本次预览值>'], ['--confirm ', '--confirm-token '],
    ['--batch-id', '--batch'], ['<ledger>', '<snapshot>'],
  ]) assert.ok(!templatesMatch(contract.replace(from, to)));
});

test('host identity and independently reviewed base must stay local', () => {
  assert.ok(/可信宿主配置 .*DS_LARK_MEMBER.*4\.2.*DS_LARK_BASE_TOKEN.*独立审核.*DS_LARK_BASE_SHA256/.test(contract));
  assert.ok(/不得硬编码.*发群.*与宿主配置及输入归属一致/.test(contract));
  assert.ok(!/DS_LARK_[A-Z_]+\s*=/.test(contract));
  assert.ok(/按上方「模式五配套命令」分别生成两路只读预览/.test(contract));
});

function safeRetry(text) {
  return /不得跨路复用确认值，不重复写成功路/.test(text) &&
    /两路均有内置回读.*日报另校验版本历史/.test(text) &&
    /先回读，已匹配跳过.*本人重试确认.*4\.2 未确认送达.*retryKey.*同一私有 HOME.*未改动账本.*原批次和原确认值.*成功后拒绝重放/.test(text);
}

test('unknown delivery preserves exact retry context and skips completed targets', () => {
  assert.ok(safeRetry(contract));
  for (const condition of ['版本历史', 'retryKey', '同一私有 HOME', '未改动账本', '原确认值', '成功后拒绝重放']) {
    assert.ok(!safeRetry(contract.replaceAll(condition, '')));
  }
});
