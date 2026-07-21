/* ================================================================
   Scene mount — inserts the ambient backdrop as the first body child.
   Style + timeline live in scene.css. See lecturer-scene-night-to-dune.md
   for the design spec.

   Usage:
     <script src="scene.js"></script>
   Add `class="has-scene"` to <body> (scene.css keys off that flag).
   ================================================================ */

(function () {
  'use strict';
  if (window.Scene) return;

  // Two smooth béziers per ridge; near ridge sits closer with a taller crest.
  const DUNE_FAR_PATH =
    'M 0 190 ' +
    'C 200 130, 380 140, 620 152 ' +
    'C 860 164, 1040 96, 1240 118 ' +
    'C 1340 128, 1400 140, 1440 132 ' +
    'L 1440 260 L 0 260 Z';
  const DUNE_NEAR_PATH =
    'M 0 150 ' +
    'C 220 60, 460 90, 700 118 ' +
    'C 940 146, 1180 62, 1440 130 ' +
    'L 1440 220 L 0 220 Z';

  // Moon body — inline SVG. Base disc + maria + craters. Every fill/stop
  // resolves from --scene-moon via color-mix, so dark theme still reads
  // as moon. Glow comes from the outer box-shadow on .scene__moon.
  const MOON_SVG =
    '<svg class="scene__moon-body" viewBox="0 0 100 100" preserveAspectRatio="xMidYMid meet">' +
      '<defs>' +
        '<radialGradient id="moonShade" cx="34%" cy="30%" r="82%">' +
          '<stop offset="0%"  class="moon-stop-hi"/>' +
          '<stop offset="60%" class="moon-stop-face"/>' +
          '<stop offset="100%" class="moon-stop-lo"/>' +
        '</radialGradient>' +
      '</defs>' +
      '<circle cx="50" cy="50" r="50" fill="url(#moonShade)"/>' +
      // Large maria patches, upper-left cluster (rough copy of the real face)
      '<g class="moon-maria">' +
        '<ellipse cx="40" cy="34" rx="12" ry="8" transform="rotate(-18 40 34)"/>' +
        '<ellipse cx="60" cy="46" rx="14" ry="9" transform="rotate(12 60 46)"/>' +
        '<ellipse cx="35" cy="58" rx="7" ry="10" transform="rotate(-8 35 58)"/>' +
        '<ellipse cx="66" cy="28" rx="5" ry="4"/>' +
        '<ellipse cx="52" cy="62" rx="6" ry="4" transform="rotate(20 52 62)"/>' +
      '</g>' +
      // Craters — sized/positioned irregularly so they read as etched
      '<g class="moon-craters">' +
        '<circle cx="28" cy="26" r="2.4"/>' +
        '<circle cx="72" cy="34" r="1.6"/>' +
        '<circle cx="76" cy="66" r="2.8"/>' +
        '<circle cx="48" cy="74" r="1.7"/>' +
        '<circle cx="22" cy="52" r="1.2"/>' +
        '<circle cx="56" cy="22" r="1.4"/>' +
        '<circle cx="18" cy="38" r="1.5"/>' +
        '<circle cx="52" cy="52" r="0.9"/>' +
        '<circle cx="38" cy="78" r="1.1"/>' +
        '<circle cx="66" cy="80" r="1.3"/>' +
      '</g>' +
    '</svg>';

  function render() {
    return (
      '<div class="scene" aria-hidden="true">' +
        '<div class="scene__sky"></div>' +
        '<div class="scene__haze"></div>' +
        '<div class="scene__stars"></div>' +
        '<div class="scene__moon">' + MOON_SVG + '</div>' +
        '<div class="scene__sun"></div>' +
        '<div class="scene__dunes-far">' +
          '<svg viewBox="0 0 1440 260" preserveAspectRatio="none">' +
            '<path d="' + DUNE_FAR_PATH + '"/>' +
          '</svg>' +
        '</div>' +
        '<div class="scene__dunes-near">' +
          '<svg viewBox="0 0 1440 220" preserveAspectRatio="none">' +
            '<path d="' + DUNE_NEAR_PATH + '"/>' +
          '</svg>' +
        '</div>' +
      '</div>'
    );
  }

  function mount() {
    if (!document.body) return;
    if (document.querySelector('.scene')) return;
    document.body.classList.add('has-scene');
    document.body.insertAdjacentHTML('afterbegin', render());
    attachFallbackDriver();
  }

  /* Fallback driver for engines that lack `animation-timeline: scroll()`.
     Writes --sky-progress on :root once per animation frame. In Chromium
     (this project's target) the CSS `@supports` block silently no-ops
     this: the styles under `@supports not (...)` don't apply and the
     variable is ignored. It is here for parity if the CSS is reused. */
  function attachFallbackDriver() {
    if (!('CSS' in window) || !CSS.supports) return;
    if (CSS.supports('animation-timeline: scroll()')) return;
    const root = document.documentElement;
    let ticking = false;
    function update() {
      const max = root.scrollHeight - root.clientHeight;
      const progress = max > 0 ? root.scrollTop / max : 0;
      root.style.setProperty('--sky-progress', progress.toFixed(4));
      ticking = false;
    }
    addEventListener('scroll', function () {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(update);
    }, { passive: true });
    update();
  }

  window.Scene = { mount };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mount);
  } else {
    mount();
  }
})();
