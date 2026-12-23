import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const skill = readFileSync(new URL('../skills/core/dev-progress-tracker/SKILL.md', import.meta.url), 'utf8');
const mode = skill.split('## 模式 5｜')[1] ?? '';

// Offline documentation contract only. No execution of examples or access to user data.
function valid(text) {
  const preview = text.match(/```text\n([^\x60]+)\n```/)?.[1].split('\n') ?? [];
  const gates = ['只读准备', '强制三行脱敏预览', '本人明确确认', '执行门槛', '逐路回读验证', '失败幂等重试'];
  return preview.length === 3 &&
    /^目标｜仅本人.*4\.3 个人页.*4\.2 表 0 \/ 表 5/.test(preview[0]) &&
    /^内容｜.*人时/.test(preview[1]) &&
    /^确认｜.*准确.*共享.*未确认不写入/.test(preview[2]) &&
    gates.every((gate, i) => text.indexOf(gate) > (i ? text.indexOf(gates[i - 1]) : -1)) &&
    /显式限定该成员.*确认令牌.*`--apply`/.test(text) &&
    /未核准时仅提供草稿和表单路径/.test(text) &&
    /仅答「准确」不外发/.test(text) &&
    /核对 4\.3 个人页.*独立回读 4\.2 表 0、表 5.*无重复/.test(text) &&
    /原 `eventId`.*先回读.*已匹配跳过.*失败目标.*再次三行预览/.test(text);
}

test('daily sync is discoverable and has separate approval, verification and retry gates', () => {
  assert.ok(/^description: .*一句话同步日报/m.test(skill));
  assert.ok(valid(mode));
  assert.ok(!/本人确认（或单句|若成员已明确要求直接记录/.test(skill));
});

test('reject incomplete or overly broad instructions', () => {
  for (const [before, after] of [
    ['目标｜仅本人', '目标｜全员'], ['内容｜', '多余一行\n内容｜'], ['确认令牌', ''],
    ['--apply', ''], ['独立回读 4.2 表 0、表 5', '只看回执'], ['已匹配跳过', '全部重投'],
    ['仅答「准确」不外发', '确认即写入'], ['未核准时仅提供草稿和表单路径', ''],
  ]) assert.equal(valid(mode.replaceAll(before, after)), false);
});

test('version-specific user login, least privilege, tenant limits and manual fallback', () => {
  assert.ok(mode.includes('该版不支持 `lark-cli auth login --as user`'));
  assert.ok(mode.includes('lark-cli auth status'));
  assert.ok(mode.includes('lark-cli auth login --domain docs,base'));
  assert.ok(mode.includes('仅在支持时指定 `--as user`'));
  assert.ok(/本人原有权限.*租户策略.*可能需要 IT 审批/.test(mode));
  assert.ok(/无 CLI.*4\.2 十秒表单.*不代表 4\.3/.test(mode));
  assert.ok(!/--(?:confirm|member)[a-z-]*/.test(mode));
});
