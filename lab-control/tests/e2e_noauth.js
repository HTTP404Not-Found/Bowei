// 不需密碼模式：頁面不輸入任何密碼，直接按暫停→啟動。 用法：NODE_PATH=$(npm root -g) node e2e_noauth.js
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const path = require('path'), fs = require('fs'), os = require('os');
const T = __dirname, d = fs.mkdtempSync(path.join(os.tmpdir(), 'labn-'));
const ec2 = path.join(d, 'ec2.txt'); fs.writeFileSync(ec2, 'i-1,hwyuan-control,running\ni-2,hwyuan-worker-1,running\n');
const env = { ...process.env, PATH: path.join(T, 'fakebin') + ':' + process.env.PATH, FAKE_EC2: ec2, FAKE_RECOVER_LOG: path.join(d, 'r.log'),
  LAB_REQUIRE_TOKEN: '0', LAB_PORT: '18798', LAB_ALLOWED_ORIGINS: 'http://127.0.0.1:18799', LAB_START_CMD: path.join(T, 'fakebin/fake_recover.sh'),
  LAB_PAUSE_FLAG: path.join(d, 'pause'), LAB_LOCK_FILE: path.join(d, 'lock'), LAB_RECOVER_STATE: path.join(d, 'x'), LAB_CACHE_TTL: '0', LAB_START_COOLDOWN: '0' };
const api = spawn('python3', ['-I', path.join(T, '../hermes/lab_api.py')], { env, stdio: 'ignore' });
const S2 = path.join(d, 'site'); fs.cpSync(path.join(T, '../../hwyuan-site/site'), S2, { recursive: true });
fs.writeFileSync(path.join(S2, 'index.html'), fs.readFileSync(path.join(S2, 'index.html'), 'utf8').replace('https://lab-api.hwyuan.uk', 'http://127.0.0.1:18798'));
const web = spawn('python3', ['-m', 'http.server', '18799', '-d', S2, '-b', '127.0.0.1'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ok = (c, m) => { if (!c) { console.log('FAIL', m); process.exitCode = 1; } else console.log('ok  ', m); };
(async () => {
  await sleep(1200);
  const b = await chromium.launch(); const pg = await b.newPage(); pg.on('dialog', x => x.accept());
  await pg.goto('http://127.0.0.1:18799/index.html'); await sleep(1500);
  ok((await pg.textContent('#lab-usd')) === '$31.25 / $50', '直接顯示餘額: ' + await pg.textContent('#lab-usd'));
  await pg.click('#lab-pause'); await sleep(2500);
  ok(!(await pg.locator('#lab-login').isVisible()), '按暫停沒有要求密碼');
  ok((await pg.textContent('#lab-state')) === '已暫停', '暫停成功');
  ok(fs.readFileSync(ec2, 'utf8').split('\n').filter(l => l.endsWith('running')).length === 0, 'EC2 都停了');
  await pg.click('#lab-resume'); await sleep(2000); await pg.click('#lab-start'); await sleep(2500);
  ok(fs.existsSync(path.join(d, 'r.log')), '按啟動 → 觸發復原程式（無密碼）');
  await b.close(); api.kill(); web.kill();
})().catch(e => { console.error(e); api.kill(); web.kill(); process.exit(1); });
