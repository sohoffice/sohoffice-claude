// Tests for src/summary.ts. Run: node vscode/claude-sessions/test-summary.mjs (Node 22.18 or later, which runs
// TypeScript as is; no npm install needed).
import assert from 'node:assert/strict';
import test from 'node:test';
import { parseSummary } from './src/summary.ts';

const reply = (heading, rule = '---\n\n') =>
  `Body.\n\n---\n\n### 執行摘要\n\n已完成。\n\n${rule}${heading}\n\n1. **合併** PR：\n   a. 是\n2. 選一個\n`;

for (const heading of ['### 需要你做的事', '### 需要您做的事', '### 需要你處理的事項', '**需要您處理的事項：**',
  '## Actions required from you']) {
  test(`counts the requests under "${heading}"`, () => {
    assert.deepEqual(parseSummary(reply(heading)).actions, ['合併 PR', '選一個']);
  });
  test(`ends the summary at "${heading}" with no rule before it`, () => {
    assert.equal(parseSummary(reply(heading, '')).text, '已完成。');
  });
}

test('a summary with no requests has none', () => {
  assert.deepEqual(parseSummary('### 執行摘要\n\n已完成。\n').actions, []);
});
