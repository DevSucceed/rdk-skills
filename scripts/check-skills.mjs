#!/usr/bin/env node
import {attribution} from './authors.mjs';
import fs from 'node:fs';
import path from 'node:path';

import { fileURLToPath } from 'node:url';
const ROOT = fs.realpathSync(path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..'));

const SECRET_RULES = [
  { name: 'GitHub Token', re: /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b/g },
  { name: 'GitHub Fine-grained Token', re: /\bgithub_pat_[A-Za-z0-9_]{20,}\b/g },
  { name: 'OpenAI/Anthropic Key', re: /\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b/g },
  { name: 'Feishu App Secret / Token', re: /\b(?:cli_[a-z0-9]{12,}|t-[a-z0-9]{16,}|u-[a-z0-9]{16,})\b/g },
  { name: 'Private IPv4', re: /\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b/g },
  { name: 'Feishu OpenID / ChatID', re: /\b(?:ou|oc|on)_[a-f0-9]{16,}\b/g },
  { name: 'CN Mobile', re: /(?<!\d)1[3-9]\d{9}(?!\d)/g },
  { name: 'CN Resident ID', re: /(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)/g },
  { name: 'Local Home Path', re: /(?:\/Users\/|\/home\/|[A-Za-z]:\\Users\\)(?!<user>|example|runner|ubuntu|demo)[A-Za-z0-9._-]{2,}\//g },
];

const IGNORE_DIRS = new Set(['.git', 'node_modules']);
const errors = [];
let skillCount = 0;
let alwaysLinkCount = 0;

function walk(dir) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    if (IGNORE_DIRS.has(ent.name)) continue;
    if (ent.name === '__pycache__' || ent.name.endsWith('.pyc')) {
      errors.push(`Forbidden cache file: ${path.relative(ROOT, path.join(dir, ent.name))}`);
      continue;
    }
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) walk(full);
    else if (/\.(md|mjs|js|ts|json|ya?ml|sh|txt)$/i.test(ent.name)) {
      const rel = path.relative(ROOT, full);
      const txt = fs.readFileSync(full, 'utf8');
      for (const rule of SECRET_RULES) {
        if (rule.re.test(txt)) errors.push(`Secret/PII violation [${rule.name}] in ${rel}`);
        rule.re.lastIndex = 0;
      }
      if (ent.name === 'SKILL.md' && !rel.split(path.sep).includes('_template')) {
        skillCount++;
        try { attribution(ROOT, path.dirname(full), txt); }
        catch (err) {
          if (err?.message?.includes('git fetch --unshallow')) errors.push(err.message);
          else errors.push('署名、历史或内容校验未通过，请补充真实个人 author 或以真实身份提交');
        }
        const dirName = path.basename(path.dirname(full));
        if (!/^dev-[a-z0-9]+(-[a-z0-9]+)*$/.test(dirName)) {
          errors.push(`Skill directory must use dev-* prefix: ${rel}`);
        }
        const lines = txt.split('\n').length;
        if (lines > 500) errors.push(`SKILL.md exceeds 500 lines (${lines}): ${rel}`);
        if (/^\s*always_link:\s*true\b/m.test(txt)) alwaysLinkCount++;
        if (/TODO_FILL|PLACEHOLDER_/.test(txt)) errors.push(`Unfilled placeholder in ${rel}`);
      }
    }
  }
}

walk(ROOT);
if (alwaysLinkCount > 7) errors.push(`always_link skills (${alwaysLinkCount}) exceed hard cap 7`);
if (errors.length) {
  console.error('FAIL:\n' + errors.map(e => ' - ' + e).join('\n'));
  process.exit(1);
}
console.log(`PASS: ${skillCount} skill(s) checked, always_link=${alwaysLinkCount}/7, 0 secret/PII violations.`);
