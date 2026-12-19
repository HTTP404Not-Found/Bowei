// 用法：node e2e.js  （需要 playwright；LAB_REQUIRE_TOKEN=1 的 API：狀態可看、按鈕被拒時顯示提示）。免密碼流程見 e2e_noauth.js
const { chromium } = require('playwright');
const { spawn, execSync } = require('child_process');
const path = require('path'), fs = require('fs'), os = require('os');
const T = __dirname, SITE = path.join(T, '../../hwyuan-site/site');
const d = fs.mkdtempSync(path.join(os.tmpdir(), 'lab-'));
const ec2 = path.join(d, 'ec2.txt'); fs.writeFileSync(ec2, 'i-1,hwyuan-control,running\ni-2,hwyuan-worker-1,stopped\n');
const env = { ...process.env, PATH: path.join(T, 'fakebin') + ':' + process.env.PATH, FAKE_EC2: ec2, FAKE_RECOVER_LOG: path.join(d, 'r.log'),
  LAB_API_TOKEN: 'secret', LAB_REQUIRE_TOKEN: '1', LAB_PORT: '18788', LAB_ALLOWED_ORIGINS: 'http://127.0.0.1:18789', LAB_START_CMD: path.join(T, 'fakebin/fake_recover.sh'),
  LAB_PAUSE_FLAG: path.join(d, 'pause'), LAB_LOCK_FILE: path.join(d, 'lock'), LAB_RECOVER_STATE: path.join(d, 'x'), LAB_CACHE_TTL: '0' };
const api = spawn('python3', ['-I', path.join(T, '../hermes/lab_api.py')], { env, stdio: ['ignore','inherit','inherit'] });
const SITE2 = path.join(d, 'site'); fs.cpSync(SITE, SITE2, { recursive: true });
fs.writeFileSync(path.join(SITE2, 'index.html'), fs.readFileSync(path.join(SITE2, 'index.html'), 'utf8').replace('https://lab-api.hwyuan.uk', 'http://127.0.0.1:18788'));
const web = spawn('python3', ['-m', 'http.server', '18789', '-d', SITE2, '-b', '127.0.0.1'], { stdio: 'ignore' });
api.on('exit',(c,s)=>console.log('API EXIT',c,s)); api.on('error',e=>console.log('API ERR',e.message));
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  await sleep(1200);
  const b = await chromium.launch(); const pg = await b.newPage({ viewport: { width: 1000, height: 900 } });
  const errs = []; pg.on('pageerror', e => errs.push(e.message));
  await pg.goto('http://127.0.0.1:18789/index.html');
  const ok = (c, m) => { if (!c) { console.log('FAIL', m); process.exitCode = 1; } else console.log('ok  ', m); };
  await sleep(1500);
  ok((await pg.textContent('#lab-usd')) === '$31.25 / $50', '要密碼的 API 仍可看狀態: ' + await pg.textContent('#lab-usd'));
  await pg.click('#lab-start'); await sleep(1500);
  ok((await pg.textContent('#lab-msg')).includes('還是要求密碼'), '按鈕被拒時顯示更新提示: ' + await pg.textContent('#lab-msg'));
  ok(await pg.locator('#lab-login').count() === 0, '頁面沒有密碼欄');
  await b.close(); api.kill(); web.kill();
})().catch(e => { console.error(e); api.kill(); web.kill(); process.exit(1); });
