/* V4 / SIGNAL · 只做少量增强：导航滚动状态 + FAQ 互斥展开 */
(function () {
  'use strict';

  var nav = document.querySelector('.nav');
  if (nav) {
    var onScroll = function () {
      nav.classList.toggle('is-scrolled', window.scrollY > 8);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }

  var items = Array.prototype.slice.call(document.querySelectorAll('.faq__item'));
  items.forEach(function (item) {
    item.addEventListener('toggle', function () {
      if (!item.open) return;
      items.forEach(function (other) {
        if (other !== item) other.open = false;
      });
    });
  });
})();
