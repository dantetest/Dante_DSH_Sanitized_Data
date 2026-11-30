/* Hybrid：专注模式 + 顶部文件 tab 同步（不碰 app.js） */
(function () {
  'use strict';
  var body = document.body;
  var params = new URLSearchParams(location.search);
  var fontName = params.get('font');
  if (fontName) {
    ['harmony', 'noto', 'system', 'misans', 'puhuiti', 'oppo'].forEach(function (n) { body.classList.remove('wb-font-' + n); });
    body.classList.add('wb-font-' + fontName);
  }
  var btns = [document.getElementById('btnFocus'), document.getElementById('btnFocus2')].filter(Boolean);

  function setFocus(on) {
    body.classList.toggle('wb-focus', on);
    btns.forEach(function (b) {
      if (b.id === 'btnFocus') b.setAttribute('aria-pressed', String(on));
      b.title = on ? '退出专注模式' : '专注模式（Ctrl+Shift+\\）';
    });
  }
  function toggleFocus() { setFocus(!body.classList.contains('wb-focus')); }
  btns.forEach(function (b) { b.addEventListener('click', toggleFocus); });

  document.addEventListener('keydown', function (e) {
    if (e.ctrlKey && e.shiftKey && (e.key === '\\' || e.code === 'Backslash')) {
      e.preventDefault();
      toggleFocus();
    }
    if (e.key === 'Escape' && body.classList.contains('wb-focus')) setFocus(false);
  });

  // 对照台头部：在分页后插入换行，把「证件/时间/严格度」收到第二行
  function layoutHead() {
    var head = document.querySelector('.console-head');
    if (!head || head.querySelector('.wb-headbreak')) return;
    var pager = head.querySelector('.pager');
    if (!pager) return;
    var br = document.createElement('div');
    br.className = 'wb-headbreak';
    br.setAttribute('aria-hidden', 'true');
    pager.insertAdjacentElement('afterend', br);
  }
  layoutHead();
  if ('MutationObserver' in window) {
    var headObs = new MutationObserver(layoutHead);
    var host = document.getElementById('screen-console') || document.body;
    headObs.observe(host, { childList: true, subtree: true });
  }

  // 文件 tab 跟随 app.js 的 #docName
  var nameEl = document.getElementById('docName');
  var tabEl = document.getElementById('wbFileTabName');
  if (nameEl && tabEl && 'MutationObserver' in window) {
    var sync = function () {
      var t = (nameEl.textContent || '').trim();
      if (t && t !== '—') tabEl.textContent = t;
    };
    new MutationObserver(sync).observe(nameEl, { childList: true, characterData: true, subtree: true });
    sync();
  }
})();
