// Method overview told as scenes (markup and step data: scripts/build_scenes.py).
// What a scene shows is a function of its step number: every element says from which step it is
// on (data-in / data-out), which classes it gains (data-add) and, for chunk cells, which mode it
// has (data-m).  The player only moves from step to step on a timer.
(function () {
  var root = document.getElementById('scenes');
  var dataEl = document.getElementById('scenes-data');
  if (!root || !dataEl) return;

  var data = JSON.parse(dataEl.textContent);
  var svgs = Array.prototype.slice.call(root.querySelectorAll('.scene'));
  var segBtns = Array.prototype.slice.call(root.querySelectorAll('.scn-seg'));
  var segBars = segBtns.map(function (b) { return b.querySelector('.scn-bar b'); });
  var cap = root.querySelector('.scn-cap');
  var playBtn = root.querySelector('.scn-play');
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  // ---- one cue per step, in order; a segment is one entry of the navigation
  var cues = [], segs = [], total = 0;
  data.scenes.forEach(function (sc, si) {
    sc.steps.forEach(function (st, k) {
      cues.push({ si: si, k: k + 1, t0: total, d: st.d, cap: st.cap, seg: st.seg });
      if (!segs[st.seg]) segs[st.seg] = { t0: total, d: 0, first: cues.length - 1 };
      segs[st.seg].d += st.d;
      segs[st.seg].last = cues.length - 1;
      total += st.d;
    });
  });

  // ---- what each element does at which step
  function range(str) {            // "3" -> [3, Infinity], "3-7" -> [3, 7]
    var p = String(str).split('-');
    return [parseInt(p[0], 10), p.length > 1 ? parseInt(p[1], 10) : Infinity];
  }
  function each(svg, sel, fn) { Array.prototype.forEach.call(svg.querySelectorAll(sel), fn); }
  var plan = svgs.map(function (svg) {
    var shows = [], adds = [], modes = [], pulses = [];
    each(svg, '[data-in]', function (el) {
      var out = el.getAttribute('data-out');
      shows.push({ el: el, a: parseInt(el.getAttribute('data-in'), 10), b: out ? parseInt(out, 10) : Infinity });
    });
    each(svg, '[data-add]', function (el) {
      var byClass = {};                               // a class may be given for several ranges of steps
      el.getAttribute('data-add').split(';').forEach(function (item) {
        var p = item.split(':');
        (byClass[p[1]] = byClass[p[1]] || []).push(range(p[0]));
      });
      Object.keys(byClass).forEach(function (cls) { adds.push({ el: el, cls: cls, ranges: byClass[cls] }); });
    });
    each(svg, '[data-m]', function (el) {
      modes.push({ el: el, tl: el.getAttribute('data-m').split(';').map(function (item) {
        var p = item.split(':');
        return [parseInt(p[0], 10), p[1]];
      }) });
    });
    each(svg, '[data-pulse]', function (el) {
      pulses.push({ el: el, at: el.getAttribute('data-pulse').split(',').map(Number) });
    });
    return { shows: shows, adds: adds, modes: modes, pulses: pulses };
  });

  function apply(si, s) {
    var p = plan[si];
    p.shows.forEach(function (o) { o.el.classList.toggle('on', s >= o.a && s < o.b); });
    p.adds.forEach(function (o) {
      o.el.classList.toggle(o.cls, o.ranges.some(function (r) { return s >= r[0] && s < r[1]; }));
    });
    p.modes.forEach(function (o) {
      var m = '';
      for (var i = 0; i < o.tl.length; i++) if (s >= o.tl[i][0]) m = o.tl[i][1];
      if (o.el.getAttribute('data-mode') !== m) o.el.setAttribute('data-mode', m);
    });
    p.pulses.forEach(function (o) { o.el.classList.toggle('pulse', playing && o.at.indexOf(s) >= 0); });
  }

  // ---- state: the current cue, how far into it we are, and whether the clock runs
  var ci = -1, off = 0, started = 0, timer = 0, playing = false;
  var wanted = !reduce, inView = false, curScene = -1;

  function still(fn) {             // change the picture without transitions
    root.classList.add('no-anim');
    fn();
    void root.offsetWidth;
    root.classList.remove('no-anim');
  }

  function enter(i, instant) {
    var c = cues[i];
    if (c.si !== curScene) {
      still(function () { apply(c.si, 0); });       // a scene always opens empty
      svgs.forEach(function (svg, j) {
        svg.classList.toggle('is-current', j === c.si);
        svg.classList.toggle('is-past', j < c.si);
      });
      root.setAttribute('data-scene', data.scenes[c.si].id);
      curScene = c.si;
    }
    if (instant) still(function () { apply(c.si, c.k); });
    else apply(c.si, c.k);
    if (cap.innerHTML !== c.cap) cap.innerHTML = c.cap;
    segBtns.forEach(function (b, j) {
      b.classList.toggle('is-on', j === c.seg);
      if (j === c.seg) b.setAttribute('aria-current', 'step'); else b.removeAttribute('aria-current');
    });
    root.setAttribute('data-seg', c.seg);
    ci = i;
  }

  // progress of each segment: full before the current one, empty after it, running in it
  function bars() {
    var c = cues[ci], g = segs[c.seg], done = c.t0 + off - g.t0;
    segBars.forEach(function (b, j) {
      b.style.transition = 'none';
      b.style.transform = 'scaleX(' + (j < c.seg ? 1 : j > c.seg ? 0 : Math.min(1, done / g.d).toFixed(4)) + ')';
    });
    if (!playing) return;
    var b = segBars[c.seg];
    void b.offsetWidth;
    b.style.transition = 'transform ' + Math.max(0, g.d - done) + 'ms linear';
    b.style.transform = 'scaleX(1)';
  }

  function arm() {
    clearTimeout(timer);
    started = performance.now() - off;
    timer = setTimeout(next, Math.max(0, cues[ci].d - off));
  }

  function next() {
    var from = cues[ci].seg, i = (ci + 1) % cues.length;
    off = 0;
    if (i === 0) curScene = -1;                      // start over
    enter(i, false);
    if (cues[i].seg !== from) bars();
    arm();
  }

  function seek(i, offset) {
    clearTimeout(timer);
    off = offset || 0;
    enter(i, true);
    bars();
    if (playing) arm();
  }

  function paintBtn() {
    playBtn.setAttribute('data-state', playing ? 'playing' : 'paused');
    playBtn.setAttribute('aria-label', playing ? 'Pause the animation' : 'Play the animation');
  }

  function setPlaying(on) {
    if (on === playing) return;
    if (!on) {
      off = Math.min(cues[ci].d, performance.now() - started);
      clearTimeout(timer);
    }
    playing = on;
    paintBtn();
    apply(cues[ci].si, cues[ci].k);                  // start or stop the pulses
    bars();
    if (on) arm();
  }

  function sync() { setPlaying(wanted && inView && !root.hidden && !document.hidden); }

  // ---- controls
  playBtn.addEventListener('click', function () {
    wanted = !playing;
    if (wanted) inView = true;
    sync();
  });
  segBtns.forEach(function (b, j) {
    b.addEventListener('click', function () {
      if (reduce) { seek(segs[j].last, cues[segs[j].last].d); return; }   // the finished scene, no motion
      seek(segs[j].first, 0);
      wanted = true;
      inView = true;
      sync();
    });
  });
  root.addEventListener('keydown', function (e) {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    var to = Math.max(0, Math.min(segs.length - 1, cues[ci].seg + (e.key === 'ArrowRight' ? 1 : -1)));
    segBtns[to].focus();
    segBtns[to].click();
    e.preventDefault();
  });

  if ('IntersectionObserver' in window) {
    new IntersectionObserver(function (entries) {
      inView = entries[0].isIntersecting && entries[0].intersectionRatio >= 0.3;
      sync();
    }, { threshold: [0, 0.3, 0.6] }).observe(root.querySelector('.scn-stage'));
  } else {
    inView = true;
  }
  document.addEventListener('visibilitychange', sync);

  // the page shows or hides the player (Scenes / Full figure)
  root.addEventListener('scenes:show', sync);
  root.addEventListener('scenes:hide', function () { setPlaying(false); });

  if (reduce) root.classList.add('reduced');

  // ?ovt=<ms> opens the animation at that moment, paused
  var m = /[?&]ovt=(\d+)/.exec(window.location.search);
  if (m) {
    var t = Math.max(0, Math.min(total - 1, parseInt(m[1], 10))), i = cues.length - 1;
    while (i > 0 && cues[i].t0 > t) i--;
    wanted = false;
    seek(i, t - cues[i].t0);
  } else if (reduce) {
    seek(segs[0].last, cues[segs[0].last].d);
  } else {
    seek(0, 0);
  }
  paintBtn();
  sync();
})();
