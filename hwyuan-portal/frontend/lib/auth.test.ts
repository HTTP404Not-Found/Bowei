import test from 'node:test';
import assert from 'node:assert/strict';
import { suggestTenantUsername } from './auth.ts';

test('帳號名稱優先取 email @ 前面', () => {
  assert.equal(
    suggestTenantUsername({ email: 'Wai.2026@gmail.com', 'cognito:username': '8f3a2c1e-1111-2222-3333-444455556666', sub: 'x' } as never),
    'wai2026',
  );
});

test('email 太短時退回 cognito:username，再退回 sub 補綴', () => {
  assert.equal(suggestTenantUsername({ email: 'a@b.com', 'cognito:username': 'alice', sub: 'abc-def' } as never), 'alice');
  assert.match(suggestTenantUsername({ email: 'a@b.com', sub: 'abc-def-123' } as never), /^[a-z0-9]{3,20}$/);
});
