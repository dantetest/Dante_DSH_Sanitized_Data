/* V5 / OBSIDIAN · 动效：kinetic 标题、滚动揭示、计数、出口切换 */
(function () {
  'use strict';
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var params = new URLSearchParams(window.location.search);
  var isStatic = params.get('static') === '1';
  if (isStatic) document.body.classList.add('static');
  var forceCover = params.get('cover') === '1';

  /* kinetic 词语被黑条盖住 → 换词 → 揭开 */
  var kinetic = document.querySelector('.kinetic');
  if (kinetic) {
    var words = (kinetic.dataset.words || '').split(',').filter(Boolean);
    var wordEl = kinetic.querySelector('.kinetic__word');
    if (words.length && wordEl && !isStatic) {
      var i = 0;
      var cycle = function () {
        // 三线依次盖上（约 0.4s），保持被遮盖 0.55s，再换词、揭开
        kinetic.classList.add('is-covered');
        window.setTimeout(function () {
          i = (i + 1) % words.length;
          wordEl.textContent = words[i];
          window.setTimeout(function () {
            kinetic.classList.remove('is-covered');
          }, 300);
          // 每条信息停留约 4.8s 后再进入下一次遮盖
          window.setTimeout(cycle, 4800);
        }, 560);
      };
      if (!reduce) window.setTimeout(cycle, 3200);
      var target = document.getElementById('kineticTarget');
      if (target) {
        setInterval(function () {
          target.textContent = wordEl.textContent;
        }, 220);
      }
    }
  }

  /* 本地时钟（静态模式固定 09:41，保证截图/采集可复现） */
  var clock = document.getElementById('localClock');
  if (clock) {
    var fmt = function (d) {
      return 'LOCAL · ' + String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0') + ':' + String(d.getSeconds()).padStart(2, '0');
    };
    if (isStatic) {
      clock.textContent = 'LOCAL · 09:41:00';
    } else {
      var tickClock = function () { clock.textContent = fmt(new Date()); };
      tickClock();
      setInterval(tickClock, 1000);
    }
  }

  /* 顶部滚动进度 */
  var bar = document.getElementById('progressBar');
  if (bar) {
    var onScroll = function () {
      var doc = document.documentElement;
      var p = doc.scrollTop / Math.max(1, doc.scrollHeight - doc.clientHeight);
      bar.style.transform = 'scaleX(' + Math.min(1, Math.max(0, p)) + ')';
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }

  /* 滚动揭示 */
  var reveals = Array.prototype.slice.call(document.querySelectorAll('.reveal'));
  if (reveals.length) {
    if (isStatic) {
      reveals.forEach(function (el) { el.classList.add('is-in'); });
    } else if (!('IntersectionObserver' in window) || reduce) {
      reveals.forEach(function (el) { el.classList.add('is-in'); });
    } else {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) {
          if (e.isIntersecting) { e.target.classList.add('is-in'); io.unobserve(e.target); }
        });
      }, { threshold: .16, rootMargin: '0px 0px -8% 0px' });
      reveals.forEach(function (el) { io.observe(el); });
    }
  }

  /* 数字滚动 */
  var nums = Array.prototype.slice.call(document.querySelectorAll('.stats5__num'));
  var animateNum = function (el) {
    var target = parseInt(el.dataset.count || '0', 10);
    if (!target) { el.textContent = '0'; return; }
    var start = performance.now();
    var tick = function (now) {
      var p = Math.min(1, (now - start) / 900);
      el.textContent = String(Math.round(target * (1 - Math.pow(1 - p, 3))));
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };
  if (nums.length) {
    if (isStatic) {
      nums.forEach(function (el) { el.textContent = el.dataset.count || '0'; });
    } else if (reduce || !('IntersectionObserver' in window)) {
      nums.forEach(animateNum);
    } else {
      var io2 = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) {
          if (e.isIntersecting) { animateNum(e.target); io2.unobserve(e.target); }
        });
      }, { threshold: .5 });
      nums.forEach(function (el) { io2.observe(el); });
    }
  }

  /* 出口切换 */
  var section = document.querySelector('.exits5');
  var modeButtons = Array.prototype.slice.call(document.querySelectorAll('.exit-toggle [data-mode]'));
  modeButtons.forEach(function (btn) {
    btn.addEventListener('click', function () {
      if (!section) return;
      section.dataset.mode = btn.dataset.mode;
      modeButtons.forEach(function (b) { b.setAttribute('aria-pressed', String(b === btn)); });
    });
  });

  /* 涂黑黑条按住透视 */
  document.querySelectorAll('.bar[data-orig]').forEach(function (bar) {
    var orig = bar.dataset.orig;
    var show = function () { bar.classList.add('is-peek'); bar.textContent = orig; };
    var hide = function () { bar.classList.remove('is-peek'); bar.textContent = ''; };
    bar.addEventListener('pointerdown', function (e) { e.preventDefault(); show(); });
    ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (t) { bar.addEventListener(t, hide); });
    bar.addEventListener('blur', hide);
  });
  if (forceCover) {
    var kin = document.querySelector('.kinetic');
    if (kin) kin.classList.add('is-covered');
  }
})();
