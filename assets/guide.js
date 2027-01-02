/* User Guide on the main page: search, and links that open a chapter or topic (#guide-<id>).
   Without this script every chapter and topic still opens on tap. */
(function () {
  'use strict';
  var section = document.getElementById('guide');
  if (!section) return;
  var input = document.getElementById('guide-search');
  var status = document.getElementById('guide-status');

  function plain(text) { return text.toLowerCase().replace(/[‘’]/g, "'").replace(/\s+/g, ' '); }
  function words(node) { return plain(node ? node.textContent : ''); }
  var chapters = [].map.call(section.querySelectorAll('.guide-chapter'), function (node) {
    var intro = node.querySelector('.guide-intro');
    var count = node.querySelector('.guide-count');
    return {
      node: node,
      intro: intro,
      count: count,
      countText: count.textContent,
      text: words(node.querySelector('.guide-title')) + ' ' + words(intro),
      topics: [].map.call(node.querySelectorAll('.guide-topic'), function (topic) {
        var extra = topic.getAttribute('data-search');
        return { node: topic, text: words(topic) + (extra ? ' ' + plain(extra) : '') };
      })
    };
  });

  // As in the app: a chapter whose title or introduction matches is shown whole, any other chapter
  // with its matching topics only. A few hits open at once; more stay a list of titles to tap.
  var OPEN_AT_MOST = 3;
  function search() {
    var query = plain(input.value.trim());
    var hits = [];
    var found = 0;
    chapters.forEach(function (chapter) {
      var whole = chapter.text.indexOf(query) >= 0;
      var shown = 0;
      chapter.topics.forEach(function (topic) {
        var hit = topic.text.indexOf(query) >= 0;
        topic.node.hidden = !(whole || hit);
        topic.node.open = false;
        if (hit) hits.push(topic.node);
        if (!topic.node.hidden) shown++;
      });
      chapter.node.hidden = !shown;
      chapter.intro.hidden = !whole;
      chapter.count.textContent = (whole ? '' : shown + ' of ') + chapter.countText;
      chapter.node.open = !!query && shown > 0;
      found += shown;
    });
    if (query && hits.length <= OPEN_AT_MOST) hits.forEach(function (node) { node.open = true; });
    status.textContent = '';
    if (query && found) {
      status.textContent = found === 1 ? '1 topic found' : found + ' topics found';
    } else if (query) {
      var link = document.createElement('a');
      link.href = 'contact.html';
      link.textContent = 'contact page';
      status.append('Nothing in the guide mentions “' + input.value.trim() + '”. Try another word, or ask on the ', link, '.');
    }
  }
  input.addEventListener('input', search);
  input.parentNode.hidden = false;
  if (input.value) search(); // a browser puts the old search back when the visitor returns

  // The gallery above loads its pictures late, which moves the guide after the browser has jumped
  // to it. Hold the place while the page settles, until the visitor takes over.
  var release = null;
  function hold(target) {
    if (release) release();
    var events = ['wheel', 'touchstart', 'keydown', 'mousedown'];
    var observer = 'ResizeObserver' in window ? new ResizeObserver(align) : null;
    var timer = setTimeout(stop, 6000);
    function align() { target.scrollIntoView({ block: 'start', behavior: 'instant' }); }
    function stop() {
      clearTimeout(timer);
      if (observer) observer.disconnect();
      events.forEach(function (name) { removeEventListener(name, stop); });
      release = null;
    }
    events.forEach(function (name) { addEventListener(name, stop, { passive: true }); });
    release = stop;
    if (observer) observer.observe(document.body);
    align();
  }

  function follow() {
    if (release) release(); // Back, or another link: let the page go where it is sent
    var target = /^#guide(-|$)/.test(location.hash) && document.getElementById(location.hash.slice(1));
    if (!target) return;
    if (target.hidden || (target.parentNode && target.parentNode.hidden)) { input.value = ''; search(); }
    for (var node = target; node && node !== section; node = node.parentNode) {
      if (node.tagName === 'DETAILS') node.open = true;
    }
    hold(target);
  }
  addEventListener('hashchange', follow);
  follow();

  // An opened topic puts its own link in the address bar, ready to share.
  section.addEventListener('click', function (event) {
    var summary = event.target.closest('summary');
    var item = summary && summary.parentNode;
    if (item && item.id && !item.open) history.replaceState(history.state, '', '#' + item.id);
  });
})();
