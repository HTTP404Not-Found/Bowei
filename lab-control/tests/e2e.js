// 用法：node e2e.js  （需要 playwright；起假的 Hermes API + 靜態站，實際點按鈕）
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
  const errs = []; pg.on('requestfailed', r => console.log('RF', r.url(), r.failure().errorText)); pg.on('console', m => console.log('C', m.text())); pg.on('pageerror', e => errs.push(e.message));
  await pg.goto('http://127.0.0.1:18789/index.html');
  const ok = (c, m) => { if (!c) { console.log('FAIL', m); process.exitCode = 1; } else console.log('ok  ', m); };
  await sleep(1500);
  ok((await pg.textContent('#lab-state')) === '執行中' && (await pg.textContent('#lab-usd')) === '$31.25 / $50', '未登入就看得到狀態與餘額: ' + await pg.textContent('#lab-usd'));
  ok(!(await pg.locator('#lab-login').isVisible()), '未按動作前不顯示登入表單');
  await pg.click('#lab-start'); await sleep(1500);
  ok(await pg.locator('#lab-login').isVisible() && !fs.existsSync(path.join(d, 'r.log')), '沒登入按啟動 → 跳出登入表單、沒有執行');
  await pg.fill('#lab-token', 'wrong'); await pg.click('#lab-login button'); await sleep(1500);
  ok((await pg.locator('#lab-msg').textContent()).includes('密碼'), '錯誤密碼被擋');
  await pg.fill('#lab-token', 'secret'); await pg.click('#lab-login button'); await sleep(1500);
  ok((await pg.textContent('#lab-state')) === '執行中', '狀態＝執行中: ' + await pg.textContent('#lab-state'));
  ok(/^1:2\d:\d\d$|^1:30:0\d$|^1:29:\d\d$/.test(await pg.textContent('#lab-time')), '剩餘時間倒數: ' + await pg.textContent('#lab-time'));
  ok((await pg.textContent('#lab-usd')) === '$31.25 / $50', '餘額: ' + await pg.textContent('#lab-usd'));
  ok((await pg.textContent('#lab-ec2')).startsWith('1 / 2'), 'EC2: ' + await pg.textContent('#lab-ec2'));
  await pg.click('#lab-start'); await sleep(2500);
  ok(fs.existsSync(path.join(d, 'r.log')), '按啟動 → 觸發復原程式');
  pg.on('dialog', x => x.accept());
  await pg.click('#lab-pause'); await sleep(2500);
  ok((await pg.textContent('#lab-state')) === '已暫停', '暫停後顯示已暫停');
  ok(await pg.locator('#lab-start').isDisabled(), '暫停時啟動鈕停用');
  ok(fs.readFileSync(ec2, 'utf8').split('\n').filter(l => l.endsWith('running')).length === 0, '暫停後 EC2 都停了');
  await pg.click('#lab-resume'); await sleep(2500);
  ok((await pg.textContent('#lab-state')) === '執行中', '恢復後回到執行中');
  await pg.screenshot({ path: path.join(d, 'lab.png'), clip: { x: 0, y: 0, width: 1000, height: 900 } });
  await pg.locator('#lab').scrollIntoViewIfNeeded(); await pg.locator('#lab').screenshot({ path: '/tmp/lab-card.png' });
  ok(errs.length === 0, '無頁面錯誤 ' + errs.join(';'));
  await b.close(); api.kill(); web.kill();
})().catch(e => { console.error(e); api.kill(); web.kill(); process.exit(1); });
