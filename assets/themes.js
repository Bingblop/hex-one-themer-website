/* Hex One Themer website: the theme pack gallery.
 * An endless rolling tab carousel of every pack and, for the chosen one, all of its art laid out
 * the way the app's press-and-hold sheet shows it. The tabs and the manifest (#themes-data) are
 * written into index.html by tools/build_themes.py; a panel and its pictures are only built when
 * it is chosen. */
(function () {
  'use strict';
  var dataEl = document.getElementById('themes-data');
  var rail = document.getElementById('theme-rail');
  var panel = document.getElementById('theme-panel');
  if (!dataEl || !rail || !panel) return;
  var data;
  try { data = JSON.parse(dataEl.textContent); } catch (e) { return; }
  var themes = data.themes || [];
  if (!themes.length) return;

  var strip = rail.querySelector('.tabs');
  var tabs = Array.prototype.slice.call(strip.querySelectorAll('[role="tab"]'));
  var prevBtn = rail.querySelector('.rail-btn.prev');
  var nextBtn = rail.querySelector('.rail-btn.next');
  var section = document.getElementById('themes');
  var mqScheme = window.matchMedia ? window.matchMedia('(prefers-color-scheme: light)') : null;
  function isLiteFallback() {
    return !!(window.hexSite && typeof window.hexSite.isLite === 'function' && window.hexSite.isLite());
  }
  function isCalm() {
    return isLiteFallback() ||
      (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }
  var LIST_ROWS = 9;
  var DIAL_KEYS = [
    ['1', ''], ['2', 'ABC'], ['3', 'DEF'],
    ['4', 'GHI'], ['5', 'JKL'], ['6', 'MNO'],
    ['7', 'PQRS'], ['8', 'TUV'], ['9', 'WXYZ'],
    ['*', ''], ['0', '+'], ['#', '']
  ];
  var ZOOM_ICON_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/></svg>';
  var SETTINGS_GEAR_SVG = '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M19.14 12.94c.04-.31.06-.63.06-.94s-.02-.63-.06-.94l2.03-1.58a.5.5 0 0 0 .12-.64l-1.92-3.32a.5.5 0 0 0-.61-.22l-2.39.96a7.17 7.17 0 0 0-1.63-.94l-.36-2.54a.49.49 0 0 0-.49-.42h-3.84a.49.49 0 0 0-.49.42l-.36 2.54c-.58.23-1.12.55-1.63.94l-2.39-.96a.5.5 0 0 0-.61.22L2.71 8.84a.5.5 0 0 0 .12.64l2.03 1.58c-.04.31-.06.63-.06.94s.02.63.06.94l-2.03 1.58a.5.5 0 0 0-.12.64l1.92 3.32a.5.5 0 0 0 .61.22l2.39-.96c.51.39 1.05.71 1.63.94l.36 2.54c.04.24.25.42.49.42h3.84c.24 0 .45-.18.49-.42l.36-2.54c.58-.23 1.12-.55 1.63-.94l2.39.96a.5.5 0 0 0 .61-.22l1.92-3.32a.5.5 0 0 0-.12-.64l-2.03-1.58ZM12 15.6A3.6 3.6 0 1 1 12 8.4a3.6 3.6 0 0 1 0 7.2Z"/></svg>';
  /* One UI expanded Volume panel streams, matching PreviewSystemScreens.kt (left to right). */
  var VOLUME_PANEL_STREAMS = [
    { key: 'system', label: 'System', level: 67, flatNames: ['Sound vibrate', 'Graphics', 'Performance profile'] },
    { key: 'notifications', label: 'Notifications', level: 53, flatNames: ['Dolphin qs icon 48dp', 'Do not disturb on'] },
    { key: 'bixby', label: 'Bixby voice', level: 100, flatNames: ['Scribe qs icon 48dp', 'Microphone on'] },
    { key: 'ringtone', label: 'Ringtone', level: 40, flatNames: ['Sound', 'Sound mode on'] },
    { key: 'media', label: 'Media', level: 50, flatNames: ['Bluetooth cast', 'Gs music note vd'] }
  ];
  var barWellInkCache = {};
  var barProbeCanvas = null;
  var current = -1;
  var lookKey = null;       // the icon look stays chosen from pack to pack
  var near = false;         // the gallery is close to the screen: pictures may load
  var pending = [];         // work waiting for that
  var activeAccentRefresh = null;

  /* ---------- small helpers ---------- */
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function hexRgb(hex) {
    if (!hex || hex.length < 7) return [99, 226, 255];
    return [
      parseInt(hex.slice(1, 3), 16) || 0,
      parseInt(hex.slice(3, 5), 16) || 0,
      parseInt(hex.slice(5, 7), 16) || 0
    ];
  }
  function lum(hex) {
    var c = [1, 3, 5].map(function (i) {
      var v = parseInt(hex.slice(i, i + 2), 16) / 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }
  function inkOn(hex) { return lum(hex) > 0.4 ? '#10141C' : '#FFFFFF'; }
  function src(theme, file) { return data.base + theme.id + '/' + file + '?v=' + theme.v; }
  function absUrl(rel) { return new URL(rel, document.baseURI).href; }
  function cssUrl(theme, file) { return 'url("' + absUrl(src(theme, file)) + '")'; }
  function whenNear(fn) { if (near) fn(); else pending.push(fn); }
  function pct(v) { return (Math.round(v * 1000) / 1000) + '%'; }

  /* ---------- Material 3 primary accent resolver & sprite recolor ---------- */
  var accentCache = {};
  var cachedPrimaryKey = '';
  var cachedPrimaryRgb = null;
  var primaryProbe = null;
  var primaryCanvas = null;

  function resolveM3PrimaryRgb() {
    if (cachedPrimaryRgb) return cachedPrimaryRgb;
    var fallback = (mqScheme && mqScheme.matches) ? [0, 106, 138] : [99, 226, 255];
    if (!document.body) return fallback;
    try {
      if (!primaryProbe) {
        var probe = document.createElement('span');
        probe.style.cssText = 'position:fixed;left:-9999px;top:-9999px;width:1px;height:1px;pointer-events:none;color:var(--md-primary);';
        probe.setAttribute('aria-hidden', 'true');
        document.body.appendChild(probe);
        primaryProbe = probe;
      }
      var computed = window.getComputedStyle(primaryProbe).color;
      if (!computed) return fallback;
      if (!primaryCanvas) {
        primaryCanvas = document.createElement('canvas');
        primaryCanvas.width = 1;
        primaryCanvas.height = 1;
      }
      var pctx = primaryCanvas.getContext('2d', { willReadFrequently: true });
      if (!pctx) return fallback;
      pctx.clearRect(0, 0, 1, 1);
      pctx.fillStyle = computed;
      pctx.fillRect(0, 0, 1, 1);
      var px = pctx.getImageData(0, 0, 1, 1).data;
      if (px[3] === 0) return fallback;
      cachedPrimaryRgb = [px[0], px[1], px[2]];
      return cachedPrimaryRgb;
    } catch (e) {
      return fallback;
    }
  }

  function clearAccentCache() {
    Object.keys(accentCache).forEach(function (k) {
      try { URL.revokeObjectURL(accentCache[k]); } catch (e) {}
    });
    accentCache = {};
  }

  function recolorAccentSprite(img, theme, targetRgb, done) {
    try {
      var w = img.naturalWidth || img.width;
      var h = img.naturalHeight || img.height;
      if (!w || !h) { done(null); return; }
      var bg = hexRgb(theme.c.card);
      var fg = hexRgb(theme.c.accent);
      var dr = fg[0] - bg[0];
      var dg = fg[1] - bg[1];
      var db = fg[2] - bg[2];
      var denom = dr * dr + dg * dg + db * db;
      if (denom < 64) { done(null); return; }
      var nr = targetRgb[0] - bg[0];
      var ng = targetRgb[1] - bg[1];
      var nb = targetRgb[2] - bg[2];

      var canvas = document.createElement('canvas');
      canvas.width = w;
      canvas.height = h;
      var ctx = canvas.getContext('2d');
      if (!ctx) { done(null); return; }
      ctx.drawImage(img, 0, 0, w, h);
      var imgData = ctx.getImageData(0, 0, w, h);
      var d = imgData.data;
      var bgR = bg[0], bgG = bg[1], bgB = bg[2];
      for (var i = 0; i < d.length; i += 4) {
        var r = d[i] - bgR;
        var g = d[i + 1] - bgG;
        var b = d[i + 2] - bgB;
        if (r === 0 && g === 0 && b === 0) continue;
        var t = (r * dr + g * dg + b * db) / denom;
        if (t <= 0) continue;
        if (t > 1) t = 1;
        var resR = r - t * dr;
        var resG = g - t * dg;
        var resB = b - t * db;
        var outR = Math.round(bgR + t * nr + resR);
        var outG = Math.round(bgG + t * ng + resG);
        var outB = Math.round(bgB + t * nb + resB);
        d[i] = outR < 0 ? 0 : outR > 255 ? 255 : outR;
        d[i + 1] = outG < 0 ? 0 : outG > 255 ? 255 : outG;
        d[i + 2] = outB < 0 ? 0 : outB > 255 ? 255 : outB;
      }
      ctx.putImageData(imgData, 0, 0);
      if (canvas.toBlob) {
        canvas.toBlob(function (blob) {
          if (!blob) { done(null); return; }
          done(URL.createObjectURL(blob));
        }, 'image/png');
      } else {
        done(canvas.toDataURL('image/png'));
      }
    } catch (e) {
      done(null);
    }
  }

  /** A square (or [span] tiles wide) window onto one tile of a sprite sheet [w] x [h] px. */
  function sprite(x, y, tile, w, h, span) {
    var s = el('i', 'sp');
    var tw = tile * (span || 1);
    s.style.backgroundSize = pct(w / tw * 100) + ' ' + pct(h / tile * 100);
    s.style.backgroundPosition = pct(w > tw ? x / (w - tw) * 100 : 0) + ' ' + pct(h > tile ? y / (h - tile) * 100 : 0);
    return s;
  }
  function picture(theme, file, alt, w, h) {
    var img = new Image();
    img.alt = alt;
    img.width = w; img.height = h;
    img.decoding = 'async';
    img.loading = 'lazy';
    img.draggable = false;
    img.setAttribute('draggable', 'false');
    if (isLiteFallback()) img.fetchPriority = 'low';
    whenNear(function () { img.src = src(theme, file); });
    return img;
  }
  /** Sets a sprite sheet on [node] as --sheet once it has loaded, optionally recoloring to M3 primary. */
  function sheet(node, theme, file, tintToM3Primary) {
    // Never inherit the look atlas into a nested flat, controls, or status sheet while it loads.
    if (!node.dataset.sheet) node.style.setProperty('--sheet', 'none');
    whenNear(function () {
      var url = src(theme, file);
      var primaryRgb = tintToM3Primary ? resolveM3PrimaryRgb() : null;
      var pKey = primaryRgb ? primaryRgb.join(',') : '';
      if (tintToM3Primary && pKey !== cachedPrimaryKey) {
        clearAccentCache();
        cachedPrimaryKey = pKey;
      }
      var token = url + (tintToM3Primary ? '|m3:' + pKey : '');
      node.dataset.sheet = token;

      if (tintToM3Primary && accentCache[token]) {
        node.style.setProperty('--sheet', 'url("' + accentCache[token] + '")');
        node.classList.add('ready');
        return;
      }

      var probe = new Image();
      if (tintToM3Primary) probe.crossOrigin = 'anonymous';
      probe.onload = function () {
        if (node.dataset.sheet !== token) return;
        if (!tintToM3Primary) {
          node.style.setProperty('--sheet', cssUrl(theme, file));
          node.classList.add('ready');
          return;
        }
        recolorAccentSprite(probe, theme, primaryRgb, function (tintedUrl) {
          if (node.dataset.sheet !== token) {
            if (tintedUrl && tintedUrl.indexOf('blob:') === 0) {
              try { URL.revokeObjectURL(tintedUrl); } catch (e) {}
            }
            return;
          }
          if (tintedUrl) {
            accentCache[token] = tintedUrl;
            node.style.setProperty('--sheet', 'url("' + tintedUrl + '")');
          } else {
            node.style.setProperty('--sheet', cssUrl(theme, file));
          }
          node.classList.add('ready');
        });
      };
      probe.onerror = function () {
        if (node.dataset.sheet !== token) return;
        node.style.setProperty('--sheet', cssUrl(theme, file));
        node.classList.add('ready');
      };
      probe.src = url;
    });
  }
  function card(title, sub, wide) {
    var c = el('section', 'art' + (wide ? ' wide' : ''));
    var head = el('div', 'art-head');
    head.appendChild(el('h4', null, title));
    var s = el('p', 'art-sub', sub);
    head.appendChild(s);
    c.appendChild(head);
    c.sub = s;
    return c;
  }

  /* ---------- Material 3 Artwork Lightbox Popup ---------- */
  var lightbox = null;
  var lbItems = [];
  var lbIndex = 0;
  var lbThemeName = '';
  var lbReturnFocus = null;
  var lbSwipe = null;

  function ensureLightbox() {
    if (lightbox) return lightbox;
    var root = el('div', 'art-lightbox');
    root.id = 'art-lightbox';
    root.hidden = true;
    root.setAttribute('role', 'dialog');
    root.setAttribute('aria-modal', 'true');
    root.setAttribute('aria-labelledby', 'art-lightbox-title');

    var box = el('div', 'art-lightbox-card');
    var bar = el('div', 'art-lightbox-bar');
    var meta = el('div', 'art-lightbox-meta');
    var title = el('h4', 'art-lightbox-title');
    title.id = 'art-lightbox-title';
    var count = el('p', 'art-lightbox-count');
    meta.appendChild(title);
    meta.appendChild(count);

    var closeBtn = el('button', 'art-lightbox-close');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', 'Close enlarged image');
    closeBtn.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>';
    bar.appendChild(meta);
    bar.appendChild(closeBtn);

    var stage = el('div', 'art-lightbox-stage');
    var img = new Image();
    img.draggable = false;
    img.setAttribute('draggable', 'false');
    var shield = el('div', 'img-shield');
    shield.setAttribute('aria-hidden', 'true');

    var prev = el('button', 'art-lightbox-nav prev');
    prev.type = 'button';
    prev.setAttribute('aria-label', 'Previous artwork');
    prev.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>';

    var next = el('button', 'art-lightbox-nav next');
    next.type = 'button';
    next.setAttribute('aria-label', 'Next artwork');
    next.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>';

    stage.appendChild(img);
    stage.appendChild(shield);
    stage.appendChild(prev);
    stage.appendChild(next);

    box.appendChild(bar);
    box.appendChild(stage);
    root.appendChild(box);
    document.body.appendChild(root);

    function step(delta) {
      if (lbItems.length < 2) return;
      lbIndex = (lbIndex + delta + lbItems.length) % lbItems.length;
      renderLightbox();
    }

    closeBtn.addEventListener('click', closeLightbox);
    prev.addEventListener('click', function () { step(-1); });
    next.addEventListener('click', function () { step(1); });
    root.addEventListener('click', function (e) {
      if (e.target === root) closeLightbox();
    });
    stage.addEventListener('touchstart', function (e) {
      if (!e.touches || e.touches.length !== 1) return;
      lbSwipe = { x: e.touches[0].clientX, y: e.touches[0].clientY };
    }, { passive: true });
    stage.addEventListener('touchend', function (e) {
      if (!lbSwipe || !e.changedTouches || !e.changedTouches.length) return;
      var dx = e.changedTouches[0].clientX - lbSwipe.x;
      var dy = e.changedTouches[0].clientY - lbSwipe.y;
      lbSwipe = null;
      if (Math.abs(dx) > 42 && Math.abs(dx) > Math.abs(dy) * 1.2) {
        step(dx < 0 ? 1 : -1);
      }
    }, { passive: true });

    document.addEventListener('keydown', function (e) {
      if (!lightbox || lightbox.root.hidden) return;
      if (e.key === 'Escape') { e.preventDefault(); closeLightbox(); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
      else if (e.key === 'Tab') {
        var focusable = [closeBtn, prev, next].filter(function (btn) { return !btn.hidden; });
        if (!focusable.length) return;
        var idx = focusable.indexOf(document.activeElement);
        e.preventDefault();
        if (e.shiftKey) {
          focusable[idx <= 0 ? focusable.length - 1 : idx - 1].focus();
        } else {
          focusable[idx < 0 || idx >= focusable.length - 1 ? 0 : idx + 1].focus();
        }
      }
    });

    lightbox = { root: root, img: img, title: title, count: count, prev: prev, next: next, closeBtn: closeBtn };
    return lightbox;
  }

  function renderLightbox() {
    var lb = ensureLightbox();
    var item = lbItems[lbIndex];
    if (!item) return;
    lb.img.classList.toggle('app-icons-grid', item.poster);
    lb.img.src = item.url;
    lb.img.alt = item.alt;
    lb.title.textContent = lbThemeName + ' · ' + item.label;
    lb.count.textContent = (lbIndex + 1) + ' of ' + lbItems.length;
    var multi = lbItems.length > 1;
    lb.prev.hidden = !multi;
    lb.next.hidden = !multi;
  }

  function openLightbox(theme, items, index, trigger) {
    lbThemeName = theme.name;
    lbItems = items;
    lbIndex = index;
    lbReturnFocus = trigger || document.activeElement;
    var lb = ensureLightbox();
    renderLightbox();
    lb.root.hidden = false;
    document.documentElement.style.overflow = 'hidden';
    lb.closeBtn.focus();
  }

  function closeLightbox() {
    if (!lightbox || lightbox.root.hidden) return;
    lightbox.root.hidden = true;
    document.documentElement.style.overflow = '';
    if (lbReturnFocus && typeof lbReturnFocus.focus === 'function') {
      try { lbReturnFocus.focus({ preventScroll: true }); } catch (e) {}
    }
    lbReturnFocus = null;
  }

  /* ---------- bar & media helpers ---------- */
  function findNameIndex(names, candidates) {
    if (!names || !names.length || !candidates) return -1;
    var i, j, target;
    for (i = 0; i < candidates.length; i++) {
      target = candidates[i].toLowerCase();
      for (j = 0; j < names.length; j++) {
        if (String(names[j]).toLowerCase() === target) return j;
      }
    }
    return -1;
  }

  function isDarkPic(pic) {
    return /-night\./i.test(pic[0]) || /dark mode/i.test(pic[1]);
  }

  function orderDarkFirst(items) {
    var dark = [], light = [];
    (items || []).forEach(function (p) {
      if (isDarkPic(p)) dark.push(p); else light.push(p);
    });
    return dark.concat(light);
  }

  function srgbChannelToLinear(v) {
    var s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  }

  /**
   * Samples the bar region directly behind the rotated vertical slider's flat icon
   * (.vp-icon spans roughly x=5.5%..17.5%, y=22%..78% of the horizontal bar image)
   * using linearized WCAG relative luminance so flat pack icons stay legible on every pack.
   */
  function detectBarWellInk(theme, file, targetEl) {
    var url = src(theme, file);
    if (Object.prototype.hasOwnProperty.call(barWellInkCache, url)) {
      targetEl.classList.toggle('vp-ink-dark', barWellInkCache[url] === 'dark');
      return;
    }
    whenNear(function () {
      if (Object.prototype.hasOwnProperty.call(barWellInkCache, url)) {
        targetEl.classList.toggle('vp-ink-dark', barWellInkCache[url] === 'dark');
        return;
      }
      var probe = new Image();
      probe.crossOrigin = 'anonymous';
      probe.onload = function () {
        try {
          var w = probe.naturalWidth || probe.width;
          var h = probe.naturalHeight || probe.height;
          if (!w || !h) return;
          if (!barProbeCanvas) {
            barProbeCanvas = document.createElement('canvas');
            barProbeCanvas.width = 8;
            barProbeCanvas.height = 8;
          }
          var ctx = barProbeCanvas.getContext('2d', { willReadFrequently: true });
          if (!ctx) return;
          var sx = Math.round(w * 0.055);
          var sw = Math.max(1, Math.round(w * 0.12));
          var sy = Math.round(h * 0.22);
          var sh = Math.max(1, Math.round(h * 0.56));
          ctx.clearRect(0, 0, 8, 8);
          ctx.drawImage(probe, sx, sy, sw, sh, 0, 0, 8, 8);
          var px = ctx.getImageData(0, 0, 8, 8).data;
          var sum = 0;
          var count = 0;
          for (var i = 0; i < px.length; i += 4) {
            if (px[i + 3] < 16) continue;
            sum += 0.2126 * srgbChannelToLinear(px[i])
              + 0.7152 * srgbChannelToLinear(px[i + 1])
              + 0.0722 * srgbChannelToLinear(px[i + 2]);
            count++;
          }
          var mode = (count && (sum / count) > 0.22) ? 'dark' : 'light';
          barWellInkCache[url] = mode;
          targetEl.classList.toggle('vp-ink-dark', mode === 'dark');
        } catch (e) {
          /* Leave default light ink without permanently poisoning cache on SecurityError. */
        }
      };
      probe.src = url;
    });
  }

  function mediaDims(kind) {
    return kind === 'wall' ? [640, 1387]
      : kind === 'sbg' ? [540, 960]
      : kind === 'shdr' ? [720, 360]
      : kind === 'keys' ? [720, 504]
      : [840, 373];
  }

  function createMediaFigure(theme, file, label, kind, lbList, dimsOverride) {
    var lbIdx = lbList.length;
    lbList.push({
      url: src(theme, file),
      poster: kind === 'appicons',
      label: label,
      alt: theme.name + ': ' + label.toLowerCase()
    });
    var fig = el('figure', 'media-pic media-' + kind);
    fig.tabIndex = 0;
    fig.setAttribute('role', 'button');
    fig.setAttribute('aria-label', 'Expand ' + theme.name + ' ' + label);
    var dims = dimsOverride || mediaDims(kind);
    fig.appendChild(picture(theme, file, theme.name + ': ' + label.toLowerCase(), dims[0], dims[1]));
    var shield = el('span', 'img-shield');
    shield.setAttribute('aria-hidden', 'true');
    fig.appendChild(shield);
    var zoom = el('span', 'pic-zoom');
    zoom.setAttribute('aria-hidden', 'true');
    zoom.innerHTML = ZOOM_ICON_SVG;
    fig.appendChild(zoom);
    fig.addEventListener('click', function () {
      openLightbox(theme, lbList, lbIdx, fig);
    });
    fig.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        openLightbox(theme, lbList, lbIdx, fig);
      }
    });
    return fig;
  }

  /* ---------- one pack ---------- */
  function build(index) {
    var theme = themes[index];
    var layout = data.layouts[theme.l];
    var c = theme.c;
    var root = el('div', 'pack-body');
    var vars = {
      '--p-bg': c.bg, '--p-card': c.card, '--p-ink': inkOn(c.bg), '--p-card-ink': inkOn(c.card),
      '--p-accent': c.accent, '--p-accent-ink': inkOn(c.accent), '--p-qs-tile': c.qsTile || c.accent,
      '--p-page': c.page, '--p-page-ink': inkOn(c.page)
    };
    Object.keys(vars).forEach(function (k) { root.style.setProperty(k, vars[k]); });
    activeAccentRefresh = null;

    /* heading: name, colors, previous and next */
    var head = el('header', 'pack-head');
    var title = el('div', 'pack-title');
    var isFree = !!theme.free;
    title.appendChild(el('span', 'eyebrow', 'Pack ' + (index + 1) + ' of ' + themes.length + (isFree ? ' · Free pack' : '')));
    var titleRow = el('div', 'pack-title-row');
    titleRow.appendChild(el('h3', null, theme.name));
    if (isFree) {
      titleRow.appendChild(el('span', 'pack-free-badge', 'Free'));
    }
    title.appendChild(titleRow);
    title.appendChild(el('p', null, isFree ? 'Free pack included with Hex One Themer · All art · every look' : 'All art · every look'));
    head.appendChild(title);
    var sw = el('div', 'swatches');
    sw.setAttribute('role', 'img');
    sw.setAttribute('aria-label', theme.name + ' colors');
    [c.bg, c.card, c.accent, c.second, c.page, c.pageAccent].forEach(function (hex) {
      var i = el('i'); i.style.background = hex; i.title = hex; sw.appendChild(i);
    });
    head.appendChild(sw);
    head.appendChild(stepper(index, false));
    root.appendChild(head);

    /* Group top-level media pictures by category (listed vertically without horizontal scrolling). */
    var lbList = [];
    var picsByKind = { wall: [], card: [], keys: [], shdr: [], sbg: [], qsbg: [], other: [] };
    (layout.pics || []).forEach(function (p) {
      if (Object.prototype.hasOwnProperty.call(picsByKind, p[2])) picsByKind[p[2]].push(p);
      else picsByKind.other.push(p);
    });

    /* Wallpaper — shown above the icon style selector */
    if (picsByKind.wall.length) {
      var wallCard = card('Wallpaper', 'Tap to expand', true);
      wallCard.classList.add('art-wallpaper');
      var wallWrap = el('div', 'wall-stage');
      picsByKind.wall.forEach(function (p) {
        wallWrap.appendChild(createMediaFigure(theme, p[0], p[1], 'wall', lbList));
      });
      wallCard.appendChild(wallWrap);
      root.appendChild(wallCard);
    }

    var arts = el('div', 'arts');
    var looks = layout.looks || [];
    var partsList = layout.parts || [];
    var partsByKey = {};
    partsList.forEach(function (part) { partsByKey[part.k] = part; });
    var W = layout.atlas ? layout.atlas[0] : 0;
    var H = layout.atlas ? layout.atlas[1] : 0;
    var cards = [];
    var pickLook = null;
    var chosenLook = 0;

    /* Icon style selector — directly below wallpaper */
    if (looks.length && partsList.length) {
      chosenLook = Math.max(0, looks.map(function (l) { return l.k; }).indexOf(lookKey));
      var bar = el('div', 'looks');
      bar.appendChild(el('span', 'looks-label', 'Icon style'));
      var group = el('div', 'seg');
      group.setAttribute('role', 'radiogroup');
      group.setAttribute('aria-label', 'Icon style');
      var note = el('p', 'looks-note');
      var buttons = looks.map(function (look, i) {
        var b = el('button', look.k === 'accent' ? 'is-m3-accent' : null, look.label.replace(/colour/g, 'color').replace(/Colour/g, 'Color'));
        b.type = 'button';
        b.setAttribute('role', 'radio');
        b.addEventListener('click', function () { pickLook(i, true); });
        b.addEventListener('keydown', function (e) {
          var d = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
          if (!d) return;
          e.preventDefault();
          var n = (i + d + looks.length) % looks.length;
          pickLook(n, true);
          buttons[n].focus();
        });
        group.appendChild(b);
        return b;
      });
      var lookNotes = {
        'unique-frameless': 'Frameless Icons (Unique) — bespoke per-pack multicolor art enabled by default in Hex One Themer.',
        'regular-frameless': 'Frameless Icons (Generic) — classic Hex One Themer multicolor icons styled for this pack with no frame.',
        'unique-framed': 'Framed Icons (Unique) — bespoke per-pack multicolor art framed inside matching pack badges.',
        'regular-framed': 'Framed Icons (Generic) — classic Hex One Themer multicolor icons framed inside matching pack badges.'
      };
      pickLook = function (i, remember) {
        if (remember) lookKey = looks[i].k;
        buttons.forEach(function (b, n) {
          b.setAttribute('aria-checked', n === i ? 'true' : 'false');
          b.tabIndex = n === i ? 0 : -1;
        });
        var key = looks[i].k;
        var isAccent = key === 'accent';
        var label = looks[i].label.replace(/colour/g, 'color').replace(/Colour/g, 'Color');
        var cardLabel = label;
        note.textContent = lookNotes[key] || (isAccent
          ? 'Accent tint follows your own accent color in the app. Shown here in Material 3 primary accent.'
          : looks.length > 1 ? 'Every pack includes ' + looks.length + ' multicolor icon looks. Pick a tab to compare.' : '');
        cards.forEach(function (cd) {
          cd.card.sub.textContent = (cd.hasLooks ? cardLabel + ' · ' : '') + cd.count;
        });
        sheet(arts, theme, looks[i].file, isAccent);
        activeAccentRefresh = isAccent ? function () { sheet(arts, theme, looks[i].file, true); } : null;
      };
      if (looks.length > 1) bar.appendChild(group);
      bar.appendChild(note);
      root.appendChild(bar);
    }

    function tileFromPart(part, tileIndex) {
      var cols = Math.floor(W / part.t);
      return sprite((tileIndex % cols) * part.t, part.y + Math.floor(tileIndex / cols) * part.t, part.t, W, H);
    }

    function appendPartCard(part, wide) {
      if (!part) return;
      var cd = card(part.label, '', wide || part.kind === 'round');
      var listed = part.kind === 'list' ? Math.min(LIST_ROWS, part.names.length) : 0;
      if (listed) {
        var rows = el('ul', 'rows');
        for (var i = 0; i < listed; i++) {
          var li = el('li');
          li.appendChild(tileFromPart(part, i));
          li.appendChild(el('span', null, part.names[i]));
          rows.appendChild(li);
        }
        cd.appendChild(rows);
      }
      if (part.names.length > listed) {
        var grid = el('div', 'grid ' + part.kind + ' g-' + part.k);
        if (part.panel) {
          if (part.panel === 'light') grid.classList.add('panel-light');
          if (part.kind === 'round') {
            var panelKey = 'qs-' + part.panel;
            if (c[panelKey + '-on'] && c[panelKey + '-off']) {
              grid.style.setProperty('--qs-on', c[panelKey + '-on']);
              grid.style.setProperty('--qs-off', c[panelKey + '-off']);
            }
          }
        }
        grid.setAttribute('role', 'img');
        grid.setAttribute('aria-label', part.label + ': ' + part.names.slice(listed).join(', '));
        for (var j = listed; j < part.names.length; j++) {
          var alternate = part.alt && part.alt.indexOf(j) !== -1;
          var cell = el('span', alternate ? 'cell alt' : 'cell');
          cell.title = part.names[j];
          cell.appendChild(tileFromPart(part, j));
          grid.appendChild(cell);
        }
        cd.appendChild(grid);
      }
      if (part.hints) {
        var hints = picture(theme, part.hints[0], theme.name + ': gesture hints on dark and light screens', part.hints[1], part.hints[2]);
        hints.className = 'gesture-hints';
        cd.appendChild(hints);
      }
      var count = part.names.length + (part.hints ? ' icons · gesture hints' : '');
      if (!pickLook) cd.sub.textContent = count;
      cards.push({ card: cd, count: count, hasLooks: part.hasLooks });
      arts.appendChild(cd);
    }

    function appendFlatQsCard() {
      if (!layout.flatQs || layout.flatQs.length < 4) return;
      var fq = layout.flatQs;
      var fqCols = fq[1], fqRows = fq[2], fqNames = fq[3] || [];
      var fqW = fqCols * 60, fqH = fqRows * 60;
      var fqCard = card('Flat Quick panel icons', fqNames.length + ' flat glyphs · active tile style', true);
      var fqGrid = el('div', 'grid round g-flatqs');
      fqGrid.setAttribute('role', 'img');
      fqGrid.setAttribute('aria-label', 'Flat Quick panel icons: ' + fqNames.join(', '));
      fqNames.forEach(function (lbl, idx) {
        var cell = el('span', 'cell');
        cell.title = lbl;
        cell.appendChild(sprite((idx % fqCols) * 60, Math.floor(idx / fqCols) * 60, 60, fqW, fqH));
        fqGrid.appendChild(cell);
      });
      sheet(fqGrid, theme, fq[0], false);
      fqCard.appendChild(fqGrid);
      arts.appendChild(fqCard);
    }

    function appendStatusBarCard() {
      if (!layout.statusBar || layout.statusBar.length < 4) return;
      var sb = layout.statusBar;
      var sbCols = sb[1], sbRows = sb[2], sbNames = sb[3] || [];
      var sbW = sbCols * 72, sbH = sbRows * 72;
      var sbCard = card('Multicolor status bar icons', sbNames.length + ' featured · 300+ per pack', true);
      var sbGrid = el('div', 'grid g-statusbar');
      sbGrid.setAttribute('role', 'img');
      sbGrid.setAttribute('aria-label', 'Multicolor status bar icons: ' + sbNames.join(', '));
      sbNames.forEach(function (lbl, idx) {
        var cell = el('span', 'cell');
        cell.title = lbl;
        cell.appendChild(sprite((idx % sbCols) * 72, Math.floor(idx / sbCols) * 72, 72, sbW, sbH));
        sbGrid.appendChild(cell);
      });
      sheet(sbGrid, theme, sb[0], false);
      sbCard.appendChild(sbGrid);
      arts.appendChild(sbCard);
    }

    function appendStackedMediaCard(sectionTitle, items, kind) {
      if (!items || !items.length) return;
      var ordered = orderDarkFirst(items);
      var cd = card(sectionTitle, 'Dark & light mode · tap to expand', true);
      cd.classList.add('art-media-stack', 'art-media-' + kind);
      var stack = el('div', 'media-stack');
      ordered.forEach(function (p) {
        var dark = isDarkPic(p);
        var slot = el('div', 'media-slot ' + (dark ? 'is-dark' : 'is-light'));
        slot.appendChild(el('span', 'media-mode-label', dark ? 'Dark mode' : 'Light mode'));
        slot.appendChild(createMediaFigure(theme, p[0], p[1], kind, lbList));
        stack.appendChild(slot);
      });
      cd.appendChild(stack);
      arts.appendChild(cd);
    }

    function appendBackgroundRow(items, title) {
      if (!items || !items.length) return;
      var ordered = orderDarkFirst(items);
      var row = el('div', 'sbg-pair');
      ordered.forEach(function (p) {
        var dark = isDarkPic(p);
        var cd = card(title, (dark ? 'Dark mode' : 'Light mode') + ' · tap to expand', false);
        cd.classList.add('art-sbg-entity', dark ? 'is-dark' : 'is-light');
        cd.appendChild(createMediaFigure(theme, p[0], p[1], 'sbg', lbList));
        row.appendChild(cd);
      });
      arts.appendChild(row);
    }

    /* 1. Core icon sections: Settings, My Files, Quick panel (3D & Flat), Power menu, App info */
    var handledParts = {};
    ['settingsicon', 'myfilesicon', 'qsglyph', 'qsglyph_night'].forEach(function (k) {
      if (partsByKey[k]) {
        appendPartCard(partsByKey[k], false);
        handledParts[k] = true;
      }
    });
    appendFlatQsCard();
    appendBackgroundRow(picsByKind.qsbg, 'Quick panel background');
    ['powermenu', 'appinfo'].forEach(function (k) {
      if (partsByKey[k]) {
        appendPartCard(partsByKey[k], true);
        handledParts[k] = true;
      }
    });

    /* 2. Multicolor status bar icons — directly below App info buttons */
    appendStatusBarCard();

    /* 3. Navigation bar art (+ gesture hints) — directly under status bar icons */
    if (partsByKey.navbar) {
      appendPartCard(partsByKey.navbar, true);
      handledParts.navbar = true;
    }

    /* 4. Stacked Dark/Light showcase sections directly under Navigation bar */
    appendStackedMediaCard('Notification cards', picsByKind.card, 'card');
    appendStackedMediaCard('Samsung Keyboard', picsByKind.keys, 'keys');
    appendStackedMediaCard('Settings header', picsByKind.shdr, 'shdr');
    appendBackgroundRow(picsByKind.sbg, 'Settings background');
    if (picsByKind.other.length) {
      appendStackedMediaCard('Additional artwork', picsByKind.other, 'card');
    }

    /* Miscellaneous artwork: Dark mode first, then Light mode */
    ['misc_night', 'misc'].forEach(function (k) {
      if (partsByKey[k]) {
        appendPartCard(partsByKey[k], true);
        handledParts[k] = true;
      }
    });

    /* Any unforeseen extra icon parts (other than lockscreen) */
    partsList.forEach(function (part) {
      if (!handledParts[part.k] && part.k !== 'lockscreen') {
        appendPartCard(part, false);
        handledParts[part.k] = true;
      }
    });

    /* 5. Lock screen & fingerprint + Lock screen clock, PIN & pattern art */
    if (partsByKey.lockscreen) {
      appendPartCard(partsByKey.lockscreen, false);
      handledParts.lockscreen = true;
    }
    var hasLockArt = !!(layout.lockArt && layout.lockArt.length);
    var fpName = theme.fpAnim && theme.fpAnim.name ? theme.fpAnim.name : '';
    if (hasLockArt || fpName) {
      var fpLabel = fpName ? (hasLockArt ? ' · Fingerprint FX: ' : 'Fingerprint FX: ') + fpName : '';
      var laCard = card('Lock screen clock, PIN & pattern art', (hasLockArt ? 'Custom lock screen artwork' : '') + fpLabel);
      if (hasLockArt) {
        var laGrid = el('div', 'custom-strip lock-strip');
        layout.lockArt.forEach(function (item) {
          var fig = el('figure', 'mini-art mini-' + item[2]);
          var dims = item[2] === 'clock' ? [360, 144] : item[2] === 'pin' ? [192, 192] : [96, 96];
          fig.appendChild(picture(theme, item[0], theme.name + ': ' + item[1].toLowerCase(), dims[0], dims[1]));
          fig.appendChild(el('figcaption', null, item[1]));
          laGrid.appendChild(fig);
        });
        laCard.appendChild(laGrid);
      }
      arts.appendChild(laCard);
    }

    /* 6. Controls and dialers use each available mode from the shared sheet. */
    var ps = layout.sheet;
    var modes = layout.modes || [];
    if (modes.length) {
      var PW = ps && ps[1] * 96, PH = ps && ps[2] * 96;
      var at = function (cellInfo, span) { return sprite(cellInfo[1] * 96, cellInfo[2] * 96, 96, PW, PH, span); };
      var parts = el('div', 'arts-parts');
      parts.style.display = 'contents';
      modes.forEach(function (mode) {
        var count = mode.switches.length + (mode.oneuiSwitches || []).length + mode.controls.length;
        if (!ps || !count) return;
        var cd = card('Switches, checkboxes and radios', mode.label + ' · ' + count + (count === 1 ? ' item' : ' items'), true);
        cd.classList.add('art-controls');
        var surface = el('div', 'surface ' + mode.k);
        if (mode.switches.length || (mode.oneuiSwitches && mode.oneuiSwitches.length)) {
          var rows = el('ul', 'rows switches');
          mode.switches.forEach(function (s) {
            var li = el('li');
            li.appendChild(el('span', null, s[0]));
            var pic = at(s, 2);
            pic.classList.add('switch');
            pic.setAttribute('role', 'img');
            pic.setAttribute('aria-label', 'Switch, ' + s[0].toLowerCase());
            li.appendChild(pic);
            rows.appendChild(li);
          });
          (mode.oneuiSwitches || []).forEach(function (s) {
            var li = el('li');
            li.appendChild(el('span', null, 'One UI · ' + s[0]));
            var pic = at(s, 2);
            pic.classList.add('switch');
            pic.setAttribute('role', 'img');
            pic.setAttribute('aria-label', 'One UI switch, ' + s[0].toLowerCase());
            li.appendChild(pic);
            rows.appendChild(li);
          });
          surface.appendChild(rows);
        }
        if (mode.controls.length) {
          var grid = el('div', 'grid plain');
          grid.setAttribute('role', 'img');
          grid.setAttribute('aria-label', 'Checkbox and radio button art, ' + mode.label.toLowerCase());
          mode.controls.forEach(function (p) {
            var cell = el('span', 'cell'); cell.title = p[0]; cell.appendChild(at(p)); grid.appendChild(cell);
          });
          surface.appendChild(grid);
        }
        cd.appendChild(surface);
        parts.appendChild(cd);
      });
      modes.forEach(function (mode) {
        var hasPanel = mode.panel || mode.key;
        if (!hasPanel && !mode.dial.length) return;
        var cd = card('Phone dialer art', mode.label + ' · ' + (mode.dial.length + (hasPanel ? 1 : 0)));
        var box = el('div', 'dial');
        if (hasPanel) {
          var fig = el('figure', 'keypad ' + mode.k);
          fig.setAttribute('role', 'img');
          fig.setAttribute('aria-label', theme.name + ': dialpad, ' + mode.label.toLowerCase());
          if (mode.panel) fig.appendChild(picture(theme, mode.panel, '', 480, 604));
          var keysOverlay = el('div', 'keypad-keys');
          keysOverlay.setAttribute('aria-hidden', 'true');
          if (mode.key) {
            keysOverlay.style.setProperty('--key-art', cssUrl(theme, mode.key));
            var ink = mode.keyInk || (mode.k === 'day' ? c.pageInk : c.ink);
            keysOverlay.style.setProperty('--key-ink', ink);
            if (lum(ink) > 0.4) fig.classList.add('light-ink');
          }
          DIAL_KEYS.forEach(function (k) {
            var key = el('span', 'keypad-key');
            key.appendChild(el('span', 'keypad-num', k[0]));
            key.appendChild(el('span', 'keypad-sub', k[1]));
            keysOverlay.appendChild(key);
          });
          fig.appendChild(keysOverlay);
          var padShield = el('span', 'img-shield');
          padShield.setAttribute('aria-hidden', 'true');
          fig.appendChild(padShield);
          box.appendChild(fig);
        }
        if (ps && mode.dial.length) {
          var grid = el('div', 'grid g-dial');
          grid.setAttribute('role', 'img');
          grid.setAttribute('aria-label', 'Dialer buttons: ' + mode.dial.map(function (p) { return p[0]; }).join(', '));
          mode.dial.forEach(function (p) {
            var cell = el('span', p[3] === 'alt' ? 'cell alt' : 'cell');
            cell.title = p[0];
            cell.appendChild(at(p));
            grid.appendChild(cell);
          });
          box.appendChild(grid);
        }
        cd.appendChild(box);
        parts.appendChild(cd);
      });
      if (ps) sheet(parts, theme, ps[0], false);
      arts.appendChild(parts);
    }

    /* 7. Volume & brightness pack-art bars (50% full + 3D module icon in dark left area)
     *    and the full expanded One UI Volume bar panel underneath with per-pack flat icons */
    if (layout.bars && layout.bars.length) {
      var barCard = card('Volume & brightness bars', '50% filled with 3D module icons · expanded Volume panel with pack flat icons', true);
      barCard.classList.add('art-bars');

      var resolve3dBarIcon = function (modeKey, candidates) {
        if (!W || !H) return null;
        var primary = (modeKey === 'night' && partsByKey.qsglyph_night) ? partsByKey.qsglyph_night : partsByKey.qsglyph;
        if (primary) {
          var idx = findNameIndex(primary.names, candidates);
          if (idx >= 0) return tileFromPart(primary, idx);
        }
        if (primary !== partsByKey.qsglyph && partsByKey.qsglyph) {
          var fallbackIdx = findNameIndex(partsByKey.qsglyph.names, candidates);
          if (fallbackIdx >= 0) return tileFromPart(partsByKey.qsglyph, fallbackIdx);
        }
        return null;
      };

      var barGrid = el('div', 'hb-modes');
      layout.bars.forEach(function (item) {
        var modeFile = item[0], modeKey = item[2];
        var box = el('div', 'hb-mode');
        whenNear(function () { box.style.setProperty('--bar-art', cssUrl(theme, modeFile)); });

        [
          { label: 'Brightness', names: ['Brightness full', 'Brightness medium', 'Brightness low'] },
          { label: 'Media volume', names: ['Audio media note solid', 'Musicnote small', 'Sound'] }
        ].forEach(function (spec) {
          var track = el('div', 'hb-track');
          track.setAttribute('role', 'img');
          track.setAttribute('aria-label', theme.name + ': ' + spec.label + ' bar, 50% full');
          track.title = spec.label + ' (50%)';

          var dim = el('span', 'hb-dim');
          dim.setAttribute('aria-hidden', 'true');
          var fill = el('span', 'hb-fill');
          fill.setAttribute('aria-hidden', 'true');
          fill.appendChild(el('span', 'hb-fill-art'));
          var iconWrap = el('span', 'hb-icon');
          iconWrap.setAttribute('aria-hidden', 'true');
          var iconSprite = resolve3dBarIcon(modeKey, spec.names);
          if (iconSprite) iconWrap.appendChild(iconSprite);

          track.appendChild(dim);
          track.appendChild(fill);
          track.appendChild(iconWrap);
          box.appendChild(track);
        });

        barGrid.appendChild(box);
      });
      barCard.appendChild(barGrid);

      /* Full expanded One UI Volume bar panel underneath, using this pack's own flat icons */
      var fqBar = layout.flatQs && layout.flatQs.length >= 4 ? layout.flatQs : null;
      var fqCols = fqBar ? fqBar[1] : 0;
      var fqW = fqBar ? fqCols * 60 : 0;
      var fqH = fqBar ? fqBar[2] * 60 : 0;
      var fqNames = fqBar ? (fqBar[3] || []) : [];

      var vpSection = el('div', 'vp-section');
      vpSection.appendChild(el('p', 'vp-heading', 'Full volume panel · ' + theme.name + ' flat icons'));
      var vpPanels = el('div', 'vp-panels');
      if (fqBar) sheet(vpPanels, theme, fqBar[0], false);

      layout.bars.forEach(function (item) {
        var modeFile = item[0];
        var wrap = el('div', 'vp-mode');
        whenNear(function () { wrap.style.setProperty('--bar-art', cssUrl(theme, modeFile)); });
        detectBarWellInk(theme, modeFile, wrap);

        var vpPanel = el('div', 'vp-panel');
        vpPanel.setAttribute('role', 'group');
        vpPanel.setAttribute('aria-label', theme.name + ' full volume panel');

        var vpHead = el('div', 'vp-head');
        vpHead.appendChild(el('span', 'vp-title', 'Volume'));
        var gear = el('span', 'vp-gear');
        gear.setAttribute('aria-hidden', 'true');
        gear.innerHTML = SETTINGS_GEAR_SVG;
        vpHead.appendChild(gear);
        vpPanel.appendChild(vpHead);

        var sliders = el('div', 'vp-sliders');
        VOLUME_PANEL_STREAMS.forEach(function (stream) {
          var slider = el('div', 'vp-slider');
          slider.style.setProperty('--lvl', stream.level + '%');
          slider.title = stream.label + ' · ' + stream.level + '%';
          slider.setAttribute('role', 'img');
          slider.setAttribute('aria-label', stream.label + ' volume, ' + stream.level + '%');

          var track = el('div', 'vp-track');
          var dim = el('span', 'vp-dim');
          dim.setAttribute('aria-hidden', 'true');
          var fill = el('span', 'vp-fill');
          fill.setAttribute('aria-hidden', 'true');
          fill.appendChild(el('span', 'vp-fill-art'));
          var iconWrap = el('span', 'vp-icon');
          iconWrap.setAttribute('aria-hidden', 'true');
          if (fqBar) {
            var fIdx = findNameIndex(fqNames, stream.flatNames);
            if (fIdx >= 0) {
              iconWrap.appendChild(sprite((fIdx % fqCols) * 60, Math.floor(fIdx / fqCols) * 60, 60, fqW, fqH));
            }
          }

          track.appendChild(dim);
          track.appendChild(fill);
          track.appendChild(iconWrap);
          slider.appendChild(track);
          sliders.appendChild(slider);
        });
        vpPanel.appendChild(sliders);
        wrap.appendChild(vpPanel);
        vpPanels.appendChild(wrap);
      });

      vpSection.appendChild(vpPanels);
      barCard.appendChild(vpSection);
      arts.appendChild(barCard);
    }

    /* 8. Keep the light and dark dialog frames on their own surfaces. */
    var dialogs = layout.dialogBox || [];
    dialogs.forEach(function (dialog) {
      var dlgCard = card('Popup dialog boxes', dialog[1], dialogs.length === 1);
      var frame = el('figure', 'mini-dlg ' + dialog[2]);
      frame.appendChild(picture(theme, dialog[0], theme.name + ': ' + dialog[1] + ' popup dialog box', 460, 170));
      dlgCard.appendChild(frame);
      arts.appendChild(dlgCard);
    });

    /* 9. Application icons custom art (all 103 Samsung & Google app icons — last picture) */
    if (layout.appIcons && layout.appIcons.length >= 3) {
      var ai = layout.appIcons;
      var aiCard = card('Application icons · ' + theme.name, 'All 103 custom app icons · Samsung & Google · tap to expand', true);
      aiCard.classList.add('art-appicons');
      var aiFig = createMediaFigure(theme, ai[0], 'Application icons (all 103)', 'appicons', lbList, [ai[1], ai[2]]);
      aiFig.className = 'app-icons-pic';
      aiFig.setAttribute('aria-label', 'Expand ' + theme.name + ' application icons');
      aiCard.appendChild(aiFig);
      arts.appendChild(aiCard);
    }

    if (pickLook) pickLook(chosenLook, false);
    root.appendChild(arts);

    var foot = el('footer', 'pack-foot');
    foot.appendChild(stepper(index, true));
    root.appendChild(foot);
    return root;
  }

  /** Previous / next pack buttons; the ones under a pack name the packs and jump back to its top. */
  function stepper(index, named) {
    var box = el('div', 'stepper' + (named ? ' named' : ''));
    [-1, 1].forEach(function (d) {
      var to = (index + d + themes.length) % themes.length;
      var b = el('button', d < 0 ? 'prev' : 'next');
      b.type = 'button';
      var arrow = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + (d < 0 ? 'M15 5l-7 7 7 7' : 'M9 5l7 7-7 7') + '"/></svg>';
      b.innerHTML = arrow;
      if (named) {
        var label = el('span', null, themes[to].name);
        if (d < 0) b.appendChild(label); else b.insertBefore(label, b.firstChild);
      }
      b.setAttribute('aria-label', (d < 0 ? 'Previous pack: ' : 'Next pack: ') + themes[to].name);
      b.addEventListener('click', function () {
        select(to, { top: named });
      });
      box.appendChild(b);
    });
    return box;
  }

  /* ---------- endless looping carousel setup ---------- */
  var endless = tabs.length > 1;
  var leftClones = [];
  var rightClones = [];
  var wrapping = false;

  function makeClone(tab, i) {
    var clone = tab.cloneNode(true);
    clone.removeAttribute('id');
    clone.removeAttribute('role');
    clone.removeAttribute('aria-selected');
    clone.removeAttribute('aria-controls');
    clone.setAttribute('aria-hidden', 'true');
    clone.tabIndex = -1;
    clone.addEventListener('click', function (e) {
      if (dragged) { e.preventDefault(); return; }
      select(i, { fromTab: clone });
    });
    return clone;
  }

  if (endless) {
    var leftFrag = document.createDocumentFragment();
    var rightFrag = document.createDocumentFragment();
    tabs.forEach(function (tab, i) {
      var lc = makeClone(tab, i);
      var rc = makeClone(tab, i);
      leftClones.push(lc);
      rightClones.push(rc);
      leftFrag.appendChild(lc);
      rightFrag.appendChild(rc);
    });
    strip.insertBefore(leftFrag, tabs[0]);
    strip.appendChild(rightFrag);
  }

  function loopWidth() {
    if (!endless || !leftClones.length || !tabs.length) return 0;
    return tabs[0].offsetLeft - leftClones[0].offsetLeft;
  }

  function wrapLoop() {
    if (!endless || wrapping) return;
    var w = loopWidth();
    if (w <= 0 || strip.scrollWidth <= strip.clientWidth + 4) return;
    var sl = strip.scrollLeft;
    if (sl < w * 0.45) {
      wrapping = true;
      strip.scrollLeft = sl + w;
      if (drag) drag.left += w;
      wrapping = false;
    } else if (sl >= w * 1.55) {
      wrapping = true;
      strip.scrollLeft = sl - w;
      if (drag) drag.left -= w;
      wrapping = false;
    }
  }

  function nearestTabCopy(index) {
    var real = tabs[index];
    if (!endless) return real;
    var center = strip.scrollLeft + strip.clientWidth / 2;
    var candidates = [leftClones[index], real, rightClones[index]];
    var best = real;
    var bestDist = Infinity;
    for (var k = 0; k < candidates.length; k++) {
      var c = candidates[k];
      if (!c) continue;
      var dist = Math.abs((c.offsetLeft + c.offsetWidth / 2) - center);
      if (dist < bestDist) {
        bestDist = dist;
        best = c;
      }
    }
    return best;
  }

  /* ---------- choosing a pack ---------- */
  function select(index, opts) {
    opts = opts || {};
    if (index === current) return;
    current = index;
    var theme = themes[index];
    tabs.forEach(function (t, i) {
      var active = i === index;
      t.setAttribute('aria-selected', active ? 'true' : 'false');
      t.tabIndex = active ? 0 : -1;
      if (leftClones[i]) leftClones[i].classList.toggle('is-selected', active);
      if (rightClones[i]) rightClones[i].classList.toggle('is-selected', active);
    });
    panel.setAttribute('aria-labelledby', tabs[index].id);
    var body = build(index);
    var old = panel.querySelector('.pack-body');
    if (old) panel.replaceChild(body, old); else panel.appendChild(body);
    if (!isCalm() && old) { body.classList.add('in'); }
    var targetTab = opts.fromTab || (opts.instant ? tabs[index] : nearestTabCopy(index));
    reveal(targetTab, opts.instant);
    if (opts.focus) tabs[index].focus({ preventScroll: true });
    if (opts.top) {
      var y = panel.getBoundingClientRect().top + window.scrollY - 66 - rail.offsetHeight - 8;
      window.scrollTo({ top: y, behavior: isCalm() ? 'auto' : 'smooth' });
    }
    if (opts.hash !== false && window.history && history.replaceState) {
      try { history.replaceState(null, '', '#theme-' + theme.id); } catch (e) { /* file: pages */ }
    }
  }

  /** Scrolls the strip, never the page, so that [tab] is comfortably in view. */
  function reveal(tab, instant) {
    if (!tab) return;
    if (instant && endless) {
      var centered = tab.offsetLeft - (strip.clientWidth - tab.offsetWidth) / 2;
      strip.scrollLeft = Math.max(0, centered);
      wrapLoop();
      return;
    }
    var room = 56;
    var left = tab.offsetLeft - room;
    var right = tab.offsetLeft + tab.offsetWidth + room;
    var to = strip.scrollLeft;
    if (left < strip.scrollLeft) to = left;
    else if (right > strip.scrollLeft + strip.clientWidth) to = right - strip.clientWidth;
    if (to !== strip.scrollLeft) strip.scrollTo({ left: Math.max(0, to), behavior: instant || isCalm() ? 'auto' : 'smooth' });
  }

  tabs.forEach(function (tab, i) {
    tab.addEventListener('click', function (e) {
      if (dragged) { e.preventDefault(); return; }
      select(i, { fromTab: tab });
    });
  });
  strip.addEventListener('keydown', function (e) {
    var i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    var n = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : null;
    if (n === null) return;
    e.preventDefault();
    n = (n + tabs.length) % tabs.length;
    select(n, { focus: true });
  });

  /* ---------- the rolling endless strip: arrows, wheel, drag ---------- */
  function edges() {
    wrapLoop();
    if (endless) {
      var overflowing = loopWidth() > strip.clientWidth + 4;
      prevBtn.hidden = !overflowing;
      nextBtn.hidden = !overflowing;
      rail.classList.toggle('at-start', !overflowing);
      rail.classList.toggle('at-end', !overflowing);
      return;
    }
    var max = strip.scrollWidth - strip.clientWidth;
    var start = strip.scrollLeft <= 2, end = strip.scrollLeft >= max - 2;
    prevBtn.hidden = max <= 4 || start;
    nextBtn.hidden = max <= 4 || end;
    rail.classList.toggle('at-start', start);
    rail.classList.toggle('at-end', end);
  }
  function page(dir) {
    wrapLoop();
    strip.scrollBy({ left: dir * Math.max(160, strip.clientWidth * 0.72), behavior: isCalm() ? 'auto' : 'smooth' });
  }
  prevBtn.addEventListener('click', function () { page(-1); });
  nextBtn.addEventListener('click', function () { page(1); });
  strip.addEventListener('scroll', edges, { passive: true });
  window.addEventListener('resize', edges);

  strip.addEventListener('wheel', function (e) {
    if (e.ctrlKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;   // a sideways wheel scrolls it already
    var d = e.deltaY * (e.deltaMode === 1 ? 32 : 1);
    if (!endless) {
      var max = strip.scrollWidth - strip.clientWidth;
      if ((d < 0 && strip.scrollLeft <= 0) || (d > 0 && strip.scrollLeft >= max - 1)) return;
    }
    e.preventDefault();
    strip.scrollBy({ left: d, behavior: 'auto' });
    wrapLoop();
  }, { passive: false });

  var dragged = false;
  var drag = null;
  strip.addEventListener('pointerdown', function (e) {
    if (e.pointerType !== 'mouse' || e.button !== 0) return;   // touch scrolls natively
    drag = { x: e.clientX, left: strip.scrollLeft, moved: false };
    dragged = false;
  });
  window.addEventListener('pointermove', function (e) {
    if (!drag) return;
    var dx = e.clientX - drag.x;
    if (!drag.moved && Math.abs(dx) < 6) return;
    drag.moved = true;
    dragged = true;
    rail.classList.add('dragging');
    strip.scrollLeft = drag.left - dx;
    wrapLoop();
  });
  function drop() {
    if (!drag) return;
    drag = null;
    rail.classList.remove('dragging');
    setTimeout(function () { dragged = false; }, 0);   // after the click that ends the drag
  }
  window.addEventListener('pointerup', drop);
  window.addEventListener('pointercancel', drop);
  strip.addEventListener('dragstart', function (e) { e.preventDefault(); });

  /* ---------- live refresh Accent tint when OS color scheme / M3 primary changes ---------- */
  if (mqScheme) {
    var onSchemeChange = function () {
      cachedPrimaryRgb = null;
      requestAnimationFrame(function () {
        if (activeAccentRefresh) activeAccentRefresh();
      });
    };
    if (mqScheme.addEventListener) mqScheme.addEventListener('change', onSchemeChange);
    else if (mqScheme.addListener) mqScheme.addListener(onSchemeChange);
  }

  /* ---------- pictures load when the gallery comes near ---------- */
  function arrive() {
    if (near) return;
    near = true;
    pending.splice(0).forEach(function (fn) { fn(); });
  }
  if ('IntersectionObserver' in window) {
    var margin = isLiteFallback() ? '160px 0px' : '900px 0px';
    var io = new IntersectionObserver(function (entries) {
      if (entries.some(function (en) { return en.isIntersecting; })) { io.disconnect(); arrive(); }
    }, { rootMargin: margin });
    io.observe(section || panel);
  } else {
    arrive();
  }

  /* ---------- start: the pack named in the address, else the first ---------- */
  function fromHash() {
    var m = /^#theme-([a-z0-9_-]+)$/.exec(location.hash);
    if (!m) return -1;
    for (var i = 0; i < themes.length; i++) if (themes[i].id === m[1]) return i;
    return -1;
  }
  var first = fromHash();
  select(first < 0 ? 0 : first, { instant: true, hash: false });
  edges();
  window.addEventListener('load', function () {
    if (current >= 0) reveal(tabs[current], true);
    edges();
    if (first >= 0 && section) section.scrollIntoView();
  });
  if (first >= 0 && section) arrive();
  window.addEventListener('hashchange', function () {
    var i = fromHash();
    if (i >= 0) { select(i, { hash: false }); section.scrollIntoView(); }
  });
})();
