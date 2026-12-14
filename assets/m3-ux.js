/* Hex One Themer — Material 3 Expressive UX, System Color Sync, Haptics & Low-Memory/Data Fallback */
(function () {
  'use strict';

  var docEl = document.documentElement;
  var mqMotion = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  var mqTransparency = window.matchMedia ? window.matchMedia('(prefers-reduced-transparency: reduce)') : null;
  var mqLight = window.matchMedia ? window.matchMedia('(prefers-color-scheme: light)') : null;
  var conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection || null;

  /* ---------- Low-memory / Low-data detection ---------- */
  function autoLiteReason() {
    if (conn && conn.saveData) return 'data-saver';
    if (conn && (conn.effectiveType === 'slow-2g' || conn.effectiveType === '2g')) return 'slow-network';
    if (typeof navigator.deviceMemory === 'number' && navigator.deviceMemory <= 2) return 'low-memory';
    if (typeof navigator.hardwareConcurrency === 'number' && navigator.hardwareConcurrency <= 2) return 'low-cpu';
    if (mqMotion && mqMotion.matches) return 'reduced-motion';
    if (mqTransparency && mqTransparency.matches) return 'reduced-transparency';
    return null;
  }

  var manualOverride = null;
  try {
    var saved = sessionStorage.getItem('hexnext_lite');
    if (saved === '1' || saved === '0') manualOverride = saved === '1';
  } catch (e) {}

  function isLite() {
    if (manualOverride !== null) return manualOverride;
    return autoLiteReason() !== null;
  }

  function applyLiteState() {
    var lite = isLite();
    if (lite) {
      docEl.dataset.lite = 'true';
    } else {
      delete docEl.dataset.lite;
    }
    var toggle = document.getElementById('lite-toggle');
    if (toggle) {
      toggle.setAttribute('aria-pressed', lite ? 'true' : 'false');
      var reason = manualOverride === null ? autoLiteReason() : null;
      toggle.textContent = lite
        ? (reason ? 'Lite mode (auto: ' + reason.replace('-', ' ') + ')' : 'Lite mode: ON')
        : 'Lite mode: OFF';
    }
  }

  /* ---------- Sync browser chrome theme-color with resolved Material 3 surface ---------- */
  function syncThemeColor() {
    var meta = document.querySelector('meta[name="theme-color"]');
    if (!meta) {
      meta = document.createElement('meta');
      meta.name = 'theme-color';
      document.head.appendChild(meta);
    }
    if (!document.body) return;
    var computedStyle = window.getComputedStyle ? window.getComputedStyle(document.body) : null;
    var bg = computedStyle ? computedStyle.backgroundColor : null;
    if (bg) {
      var normalized = bg.replace(/\s+/g, '').toLowerCase();
      var isZeroAlpha =
        normalized === 'transparent' ||
        /^rgba?\(\d+,\d+,\d+,0(?:\.0+)?%?\)$/.test(normalized) ||
        /^rgba?\([^)]*\/0(?:\.0+)?%?\)$/.test(normalized);
      if (!isZeroAlpha) {
        meta.setAttribute('content', bg);
      }
    }
  }

  /* ---------- Haptic feedback ---------- */
  var PATTERNS = {
    tick: 6,
    tap: 10,
    confirm: [12, 26, 16]
  };

  function haptic(kind) {
    if (isLite()) return;
    if (mqMotion && mqMotion.matches) return;
    if (!navigator.vibrate) return;
    try {
      navigator.vibrate(PATTERNS[kind] || PATTERNS.tap);
    } catch (e) {}
  }

  /* ---------- Site-wide image download & copy protection ---------- */
  var PROTECTED_SELECTOR = 'img, picture, figure, .sp, .media-pic, .arts, .phones, .phone, .keypad, .banner-top, .art-lightbox, .img-shield';

  function hardenImages(root) {
    if (!root || !root.querySelectorAll) return;
    var imgs = root.tagName === 'IMG' ? [root] : root.querySelectorAll('img');
    for (var i = 0; i < imgs.length; i++) {
      imgs[i].draggable = false;
      imgs[i].setAttribute('draggable', 'false');
    }
  }

  function isProtectedTarget(node) {
    var el = node && node.nodeType === 1 ? node : node && node.parentElement;
    if (!el || !el.closest) return false;
    if (el.closest('.play-badge-link')) return false;
    return !!el.closest(PROTECTED_SELECTOR);
  }

  function installImageProtection() {
    hardenImages(document);

    document.addEventListener('contextmenu', function (e) {
      if (isProtectedTarget(e.target)) {
        e.preventDefault();
      }
    }, true);

    document.addEventListener('dragstart', function (e) {
      if (isProtectedTarget(e.target)) {
        e.preventDefault();
      }
    }, true);

    document.addEventListener('copy', function (e) {
      if (isProtectedTarget(e.target)) {
        e.preventDefault();
        return;
      }
      var sel = window.getSelection ? window.getSelection() : null;
      if (sel && sel.rangeCount) {
        var common = sel.getRangeAt(0).commonAncestorContainer;
        if (isProtectedTarget(common)) {
          e.preventDefault();
        }
      }
    }, true);

    if ('MutationObserver' in window && document.body) {
      var mo = new MutationObserver(function (mutations) {
        for (var i = 0; i < mutations.length; i++) {
          var added = mutations[i].addedNodes;
          for (var j = 0; j < added.length; j++) {
            if (added[j].nodeType === 1) hardenImages(added[j]);
          }
        }
      });
      mo.observe(document.body, { childList: true, subtree: true });
    }
  }

  /* ---------- Expose lightweight API for themes.js and subpages ---------- */
  window.hexSite = {
    isLite: isLite,
    haptic: haptic,
    syncThemeColor: syncThemeColor
  };

  applyLiteState();

  function init() {
    applyLiteState();
    syncThemeColor();
    installImageProtection();

    /* Delegate haptics to interactive elements */
    document.addEventListener('click', function (e) {
      var target = e.target && e.target.closest ? e.target.closest('a, button, summary, label[for], .media-pic, .app-icons-pic') : null;
      if (!target || target.disabled) return;
      if (target.classList.contains('btn-primary') || target.hasAttribute('download')) {
        haptic('confirm');
      } else if (target.matches('[role="tab"], [role="radio"], .rail-btn, .stepper button')) {
        haptic('tick');
      } else {
        haptic('tap');
      }
    }, { passive: true });

    /* Lite mode manual toggle button in footer */
    var toggle = document.getElementById('lite-toggle');
    if (toggle) {
      toggle.addEventListener('click', function () {
        manualOverride = !isLite();
        try { sessionStorage.setItem('hexnext_lite', manualOverride ? '1' : '0'); } catch (e) {}
        applyLiteState();
        if (!manualOverride) haptic('tap');
      });
    }

    /* Material 3 Expressive staggered reveal on scroll (CSS bypasses in lite / reduced motion) */
    var revealNodes = document.querySelectorAll('[data-reveal]');
    if (revealNodes.length && 'IntersectionObserver' in window) {
      docEl.classList.add('js-reveal');
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          var el = entry.target;
          var delay = el.getAttribute('data-reveal-delay');
          if (delay) el.style.transitionDelay = delay + 'ms';
          el.classList.add('revealed');
          io.unobserve(el);
        });
      }, { rootMargin: '0px 0px -40px 0px', threshold: 0.06 });
      Array.prototype.forEach.call(revealNodes, function (n) { io.observe(n); });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
    window.addEventListener('load', syncThemeColor, { once: true });
  } else {
    init();
    if (document.readyState !== 'complete') {
      window.addEventListener('load', syncThemeColor, { once: true });
    }
  }

  /* React to live OS / browser changes */
  function listenMedia(mq, fn) {
    if (!mq) return;
    if (mq.addEventListener) mq.addEventListener('change', fn);
    else if (mq.addListener) mq.addListener(fn);
  }
  listenMedia(mqMotion, applyLiteState);
  listenMedia(mqTransparency, applyLiteState);
  listenMedia(mqLight, function () { requestAnimationFrame(syncThemeColor); });
  if (conn && conn.addEventListener) conn.addEventListener('change', applyLiteState);
})();
