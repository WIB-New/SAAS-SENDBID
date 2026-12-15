/* StorageHub — runtime UI partagé
   Reveal au scroll (.rv/.reveal), stagger (.rv-stagger), compteurs
   animés ([data-count]) et état de nav au scroll. */
(function () {
  'use strict';

  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ── Reveal ──────────────────────────────────────────────────── */
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      e.target.classList.add('in');
      e.target.classList.add('sh-in');
      io.unobserve(e.target);
    });
  }, { threshold: 0.12, rootMargin: '0px 0px -36px' });

  document.querySelectorAll('.rv, .reveal').forEach(function (el) {
    if (reduced) { el.classList.add('in', 'sh-in'); return; }
    io.observe(el);
  });

  /* ── Stagger : les enfants de .rv-stagger arrivent en cascade ── */
  document.querySelectorAll('.rv-stagger').forEach(function (group) {
    Array.prototype.forEach.call(group.children, function (child, i) {
      if (child.classList.contains('rv') || child.classList.contains('reveal')) {
        child.style.setProperty('--d', (i * 0.08).toFixed(2) + 's');
      } else {
        child.classList.add('reveal');
        child.style.setProperty('--d', (i * 0.08).toFixed(2) + 's');
        if (reduced) child.classList.add('sh-in'); else io.observe(child);
      }
    });
  });

  /* ── Compteurs animés : <span data-count="50" data-suffix=" GB"> ── */
  var cio = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      cio.unobserve(e.target);
      var el = e.target;
      var end = parseFloat(el.getAttribute('data-count'));
      var suffix = el.getAttribute('data-suffix') || '';
      var dur = 1300, t0 = performance.now();
      function step(t) {
        var p = Math.min(1, (t - t0) / dur);
        var v = end * (1 - Math.pow(1 - p, 3));
        el.textContent = Math.round(v).toLocaleString('fr-FR') + suffix;
        if (p < 1) requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
    });
  }, { threshold: 0.6 });
  document.querySelectorAll('[data-count]').forEach(function (el) { cio.observe(el); });

  /* ── Nav : ombre renforcée après scroll + barre de progression ── */
  var nav = document.querySelector('nav');
  var prog = document.createElement('div');
  prog.className = 'sh-progress';
  document.body.appendChild(prog);

  var onScroll = function () {
    if (nav) nav.classList.toggle('scrolled', window.scrollY > 24);
    var h = document.documentElement;
    var max = h.scrollHeight - h.clientHeight;
    prog.style.width = (max > 0 ? (h.scrollTop / max * 100) : 0) + '%';
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  /* ── Tilt 3D léger sur les éléments .tilt ────────────────────── */
  if (!reduced) {
    document.querySelectorAll('.tilt').forEach(function (el) {
      el.addEventListener('mousemove', function (e) {
        var r = el.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width - 0.5;
        var y = (e.clientY - r.top) / r.height - 0.5;
        el.style.transform = 'perspective(900px) rotateY(' + (x * 6).toFixed(2) + 'deg) rotateX(' + (-y * 6).toFixed(2) + 'deg)';
      });
      el.addEventListener('mouseleave', function () { el.style.transform = ''; });
    });
  }
})();
