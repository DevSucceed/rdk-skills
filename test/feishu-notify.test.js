import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

// Exercise the workflow itself, with no runner credentials, network or third-party packages.
const workflow = readFileSync(new URL('../.github/workflows/pr-feishu-notify.yml', import.meta.url), 'utf8');
const codeowners = readFileSync(new URL('../.github/CODEOWNERS', import.meta.url), 'utf8');
const scripts = [...workflow.matchAll(/^          script: \|\r?\n((?: {12}[^\n]*\n)+)/gm)]
  .map(match => match[1].replace(/^ {12}/gm, ''));
assert.equal(scripts.length, 2);
const send = workflow.match(/node - <<'NODE'\r?\n([\s\S]+?)\r?\n          NODE/)[1];
const env = {
  GITHUB_SERVER_URL: 'https://example.invalid', GITHUB_REPOSITORY: 'org/project',
  GITHUB_RUN_ID: '42', GITHUB_SHA: 'a'.repeat(40), GITHUB_EVENT_NAME: 'pull_request',
  GITHUB_ACTOR: 'operator', PR_NUMBER: '7', PR_DRAFT: 'false', PR_AUTHOR: 'first',
  REVIEWERS: 'First,Second', GATE_RESULT: 'success',
  FEISHU_TOPIC_WEBHOOK: 'https://example.invalid/mock',
  FEISHU_OWNER_MAP_JSON: JSON.stringify({ first: 'ou_first', second: { open_id: 'ou_second' } }),
};
const actions = 'https://example.invalid/org/project/actions/runs/42';
const bot = { FEISHU_APP_ID: 'demo', FEISHU_APP_SECRET: 'mock', FEISHU_CHAT_ID: 'room' };

async function reviewers(text) {
  const getContent = async ({ path, ref }) => {
    assert.equal(path, '.github/CODEOWNERS');
    assert.equal(ref, env.GITHUB_SHA);
    return { data: { content: Buffer.from(text).toString('base64') } };
  };
  const result = await runInNewContext(`(async () => {${scripts[0]}})()`, {
    Buffer, github: { rest: { repos: { getContent } } },
    process: { env: { ...env, BASE_SHA: env.GITHUB_SHA } },
  });
  return result.split(',');
}

async function comment(changes) {
  const calls = [];
  const createComment = async payload => calls.push(payload);
  await runInNewContext(`(async () => {${scripts[1]}})()`, {
    process: { env: { ...env, ...changes } }, github: { rest: { issues: { createComment } } },
  });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].issue_number, 7);
  return calls[0].body;
}

async function notify(changes, responseCode = 0) {
  const requests = [], logs = [], stop = {};
  const process = { env: { ...env, ...changes }, exitCode: 0, exit(code) {
    assert.equal(code, 0);
    throw stop;
  } };
  const log = (...args) => logs.push(args.join(' '));
  const fetch = async (url, options) => {
    requests.push({ url, body: JSON.parse(options.body) });
    return { ok: true, json: async () => ({ code: responseCode, tenant_access_token: 'mock' }) };
  };
  try {
    await runInNewContext(send, { process, fetch, AbortSignal, console: { log, warn: log, error: log } });
  } catch (e) {
    if (e !== stop) throw e;
  }
  const last = requests.at(-1)?.body;
  return { requests, logs, exit: process.exitCode,
    card: last?.card ?? (last?.content && JSON.parse(last.content)) };
}

test('Draft passes silently, then ready_for_review routes only to the other owner on the same SHA', async () => {
  assert.match(workflow, /types: \[opened, synchronize, reopened, ready_for_review\]/);
  const pair = await reviewers(codeowners);
  assert.equal(pair.length, 2);
  for (const i of [0, 1]) {
    const event = { ...bot, PR_AUTHOR: pair[i].toUpperCase(), REVIEWERS: pair.join(','),
      FEISHU_OWNER_MAP_JSON: JSON.stringify({ [pair[0]]: 'ou_first', [pair[1]]: 'ou_second' }) };
    const draft = await notify({ ...event, PR_DRAFT: 'true' });
    assert.equal(draft.requests.length, 0);
    const ready = await notify({ ...event, PR_DRAFT: 'false' });
    assert.equal(ready.requests.length, 2);
    assert.equal(ready.card.header.template, 'blue');
    const text = JSON.stringify(ready.card);
    assert.deepEqual(text.match(/<at id=[^>]+>/g), [i ? '<at id=ou_first>' : '<at id=ou_second>']);
    assert.ok(!text.toLowerCase().includes('@' + pair[i].toLowerCase()));
    assert.ok(!(await comment(event)).toLowerCase().includes('@' + pair[i].toLowerCase()));
  }
});

test('duplicate reviewer aliases cannot mention the author or repeat a mention', async () => {
  const { card } = await notify({ REVIEWERS: 'First,alias,Second,SECOND',
    FEISHU_OWNER_MAP_JSON: JSON.stringify({ first: 'ou_first', alias: 'ou_first', second: 'ou_second' }) });
  assert.deepEqual(JSON.stringify(card).match(/<at id=[^>]+>/g), ['<at id=ou_second>']);
});

test('failed main push has exactly one red card with a stop instruction and the Actions run', async () => {
  const { card, requests } = await notify({ GITHUB_EVENT_NAME: 'push', GATE_RESULT: 'failure' });
  assert.equal(requests.length, 1);
  assert.equal(card.header.template, 'red');
  assert.match(JSON.stringify(card), /暂停安装和同步/);
  assert.doesNotMatch(JSON.stringify(card), /可按需同步|可同步检索|已发布|green|PASS/);
  const buttons = card.elements.flatMap(e => e.actions || []);
  assert.ok(buttons.some(b => b.url === actions && b.text.content.includes('Actions')));
});

test('only successful main checks are green', async () => {
  const { card } = await notify({ GITHUB_EVENT_NAME: 'push' });
  assert.equal(card.header.template, 'green');
  assert.doesNotMatch(JSON.stringify(card), /暂停|已发布/);
});

test('missing bot settings skip or fall back to one webhook call', async () => {
  assert.equal((await notify({ FEISHU_TOPIC_WEBHOOK: '' })).requests.length, 0);
  const { requests, exit } = await notify({ ...bot, FEISHU_CHAT_ID: '' });
  assert.equal(exit, 0);
  assert.equal(requests.length, 1);
  assert.equal(requests[0].url, env.FEISHU_TOPIC_WEBHOOK);
});

test('provider failure is visible without printing provider data or switching channels', async () => {
  for (const config of [{}, bot]) {
    const { exit, requests, logs } = await notify(config, 12345);
    assert.equal(exit, 1);
    assert.equal(requests.length, 1);
    assert.ok(requests.every(r => config.FEISHU_APP_ID ? r.url.endsWith('/internal') : r.url === env.FEISHU_TOPIC_WEBHOOK));
    assert.deepEqual(logs, ['FEISHU_NOTIFY_FAILED']);
  }
});
