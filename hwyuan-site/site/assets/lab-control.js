// Lab 控制卡片：只呼叫自家的 lab-api，不載入任何第三方資源。所有文字都用 textContent，不用 innerHTML。
// 不需要密碼：直接按。若 API 仍要求密碼（舊版 Hermes），顯示提示請更新。
(function () {
  var root = document.getElementById('labctl');
  if (!root) return;
  var API = (root.getAttribute('data-api') || '').replace(/\/$/, '');
  var $ = function (id) { return document.getElementById(id); };
  var remaining = null, asof = 0, timer = null;
  root.hidden = false;

  function say(t, err) { var m = $('lab-msg'); m.textContent = t || ''; m.className = 'labctl__msg' + (err ? ' is-err' : ''); }
  function fmt(sec) {
    if (sec == null) return '—';
    sec = Math.max(0, Math.floor(sec));
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return h + ':' + String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0');
  }
  var STATE = { running: '執行中', stopped: '已停止', unknown: '未知' };

  function call(method, path) {
    return fetch(API + path, { method: method, cache: 'no-store' })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (b) {
          if (r.status === 401) throw new Error('Hermes 上的 API 還是要求密碼，請更新 lab_api.py（預設已改為免密碼）');
          if (!r.ok) throw new Error(b.error || ('錯誤 ' + r.status));
          return b;
        });
      });
  }

  function render(s) {
    var st = s.paused ? '已暫停' : (s.recovering ? '啟動中…' : (STATE[s.lab_state] || s.lab_state));
    $('lab-state').textContent = st;
    remaining = s.remaining_seconds; asof = Date.now();
    var b = s.budget;
    $('lab-usd').textContent = b ? ('$' + b.spent.toFixed(2) + (b.limit ? ' / $' + b.limit.toFixed(0) : '')) : '未提供';
    var inst = s.instances;
    $('lab-ec2').textContent = inst ? (inst.filter(function (i) { return i.state === 'running'; }).length + ' / ' + inst.length + ' 台執行中') : '無法查詢';
    $('lab-start').disabled = !!(s.paused || s.recovering);
    $('lab-pause').disabled = !!s.paused;
    $('lab-resume').disabled = !s.paused;
    var note = [];
    if (s.error) note.push(s.error);
    if (s.ec2_error) note.push('EC2：' + s.ec2_error);
    if (b && s.cap != null && b.spent >= s.cap) note.push('已達額度上限，拒絕開機');
    say(note.join('；'), note.length > 0);
    tick();
  }
  function tick() {
    clearInterval(timer);
    var show = function () { $('lab-time').textContent = remaining == null ? '—' : fmt(remaining - (Date.now() - asof) / 1000); };
    show(); timer = setInterval(show, 1000);
  }

  function refresh() {
    call('GET', '/status').then(render).catch(function (e) { say(e.message === 'Failed to fetch' ? '連不到 Hermes（可能離線）' : e.message, true); });
  }
  function act(label, method, path, confirmText) {
    if (confirmText && !window.confirm(confirmText)) return;
    say(label + '…');
    call(method, path).then(function () { say(label + '：已送出'); setTimeout(refresh, 1500); })
      .catch(function (e) { say(e.message === 'Failed to fetch' ? '連不到 Hermes（可能離線）' : e.message, true); });
  }

  $('lab-start').addEventListener('click', function () { act('啟動', 'POST', '/start'); });
  $('lab-pause').addEventListener('click', function () { act('暫停', 'POST', '/pause', '暫停會關閉全部 hwyuan-* EC2，並停止自動開機。確定嗎？'); });
  $('lab-resume').addEventListener('click', function () { act('恢復', 'POST', '/resume'); });

  refresh();
  setInterval(refresh, 60000);
})();
