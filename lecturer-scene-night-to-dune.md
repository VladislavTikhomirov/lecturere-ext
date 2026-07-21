# Scene: Arabian Night → Sunlit Dune (scroll-driven backdrop)

**Component:** ambient page backdrop for the Lecturer Assistant
**Owner surface:** `.scene` (a fixed, non-interactive layer behind all app content)
**Target runtime:** Chromium (this is a Chrome/Canvas extension → native scroll-driven CSS animations are available; no polyfill needed)
**Deliverable of this brief:** enough spec that an implementing agent can build the layer end-to-end without inventing colours, z-order, or timing.

---

## 0. The one idea to hold onto

The existing palette is *already* the scene. The dark-theme tokens are a warm night sky (near-black paper, slate-blue accent as moonlight); the light-theme tokens are literally desert colours (`--border-strong #D4C9B5` is sand, `--panel #EFE9DE` is a sun-lit ridge, `--warning #9A6E1C` is a dune shadow). The amber semantic tokens (`--warning` family) bridge the two as *dawn*.

So the scroll journey is not "add a new gradient." It is **interpolate the palette from its dark values to its light values.** Scroll position is the clock hand; the clock is a sunrise.

> **Analogy — a dimmer wired to the scroll wheel.** A normal CSS animation marches to a wall clock (`0s → 2s`). A *scroll-driven* animation marches to the scrollbar: 0% at the top of the page, 100% at the bottom. We register the sky's colours as animatable custom properties, then let the browser tween between two painted states as the user scrolls — a hardware dimmer, not a hard cut between two backgrounds.

This also means the scene **re-tunes itself per theme for free**: because every scene colour is derived from an existing token, switching the app's light/dark theme re-derives the endpoints (see §7).

---

## 1. Scene anatomy (layer stack)

The scene is a fixed, `pointer-events: none` layer pinned behind the app. Content scrolls *over* it. Five sub-layers, painted back-to-front:

```
z within .scene        what it is                     what animates on scroll
─────────────────────────────────────────────────────────────────────────────
 5  .scene__haze       thin atmospheric veil          opacity (depth cue)
 4  .scene__dunes-near foreground dune silhouette      fill colour + slow parallax
 3  .scene__sun        rising sun disc                 translateY up + fade in  (2nd half)
 3  .scene__moon       setting moon disc               translateY down + fade out (1st half)
 2  .scene__dunes-far  distant dune ridge              fill colour + faster parallax
 1  .scene__stars      tiled star field                opacity 1 → 0 (fades by dawn)
 0  .scene__sky        the sky gradient itself         --sky-top / --sky-horizon colours
─────────────────────────────────────────────────────────────────────────────
```

And where `.scene` itself sits relative to the app:

```
                 ┌─────────────────────────────┐  z-index
 app content →   │  cards, rails, bubbles       │   ≥ 0   (opaque --card/--panel surfaces)
                 │  (transparent app root bg)   │
 backdrop   →    │  .scene (fixed, inset:0)      │   -1    (pointer-events:none, contain:strict)
                 └─────────────────────────────┘
```

**Load-bearing rule for the agent:** the app root must have a *transparent* background (not `--paper`), otherwise it paints over the scene. The scene shows through wherever there is no opaque surface — page gutters, the hero region, gaps between cards. Text is **never** placed directly on the raw sky except in the deliberately-designed hero (see §8).

---

## 2. Scene tokens (add these to `:root`)

These are all *derived* from your existing spec — each line names the token it borrows from, so the mapping is auditable. Add them once in `:root`; §7 overrides only the "day" end for dark theme.

```css
:root {
  /* ── Night end — borrowed from the dark-theme surfaces + accent (moonlight) ── */
  --scene-night-zenith:  #0F0E0B; /* one notch deeper than dark --paper: top of sky   */
  --scene-night-mid:     #1A1813; /* = dark --paper                                    */
  --scene-night-horizon: #21303F; /* = dark --accent-tint: slate glow at the horizon   */
  --scene-night-dune:    #2B271F; /* = dark --panel: dune in silhouette                */
  --scene-moon:          #7FA9D6; /* = dark --accent: moonlit disc                     */
  --scene-star:          #ECE6D9; /* = dark --ink: star points                         */

  /* ── Dawn / transition — borrowed from the amber semantic (warning) family ── */
  --scene-dawn-zenith:   #4A4334; /* = dark --border-strong: warming upper sky         */
  --scene-dawn-horizon:  #9A6E1C; /* = --warning: the amber band on the horizon        */
  --scene-dawn-glow:     #D3A24F; /* = dark --warning: sun-hint / first light          */
  --scene-dawn-dune:     #6A6456; /* = --text-2: dune catching first light             */

  /* ── Day end — borrowed from the light-theme surfaces (literal sand) ── */
  --scene-day-zenith:    #F7F3EC; /* = light --paper: pale sandy sky                    */
  --scene-day-horizon:   #F6ECD8; /* = --warning-tint: sun haze on the horizon          */
  --scene-day-dune:      #D4C9B5; /* = light --border-strong: sand                      */
  --scene-day-ridge:     #EFE9DE; /* = light --panel: lit dune ridge                    */
  --scene-sun:           #F6ECD8; /* = --warning-tint: soft warm disc                   */
}
```

---

## 3. Colour choreography (three stops)

The whole journey resolves to three keyframe stops. Everything else is the browser tweening between them.

```
scroll   sky top            horizon band        dunes            celestial     stars
──────────────────────────────────────────────────────────────────────────────────
 0%      night-zenith       night-horizon       night-dune       moon (high)   visible
         #0F0E0B            #21303F (slate)     #2B271F          #7FA9D6       opacity 1
         │
 45%     dawn-zenith        dawn-horizon        dawn-dune        moon setting  fading out
         #4A4334            #9A6E1C (amber)     #6A6456          / sun edge    opacity 0
         │
100%     day-zenith         day-horizon         day-dune         sun (risen)   gone
         #F7F3EC            #F6ECD8 (haze)      #D4C9B5 (sand)   #F6ECD8       opacity 0
```

Vertical read of the same thing (top of page = top of list):

```
▲ scroll 0%     ●  ·   ·  ✦          night: deep, slate horizon, moon high
│               deep warm-black sky, cold slate glow low
│
│  scroll 45%   ░░░░░░░  ◐           dawn: amber band ignites, stars gone, moon setting
│               upper sky warms to a dusty olive-brown
│
▼ scroll 100%   ☀        pale sky    day: warm paper sky, sun risen, sand dunes
                ～～～～～～～～ dune  ridges catch light (--panel), shadows in --warning
```

**Why 45%, not 50%:** dawn should resolve slightly before the mathematical midpoint so the *bottom half* of the page reads as settled daylight (that's where the working UI — chat, results — usually lives). Tune the stop, don't treat it as sacred.

---

## 4. Mechanism — the scroll timeline

### 4.1 Register the animated properties

A plain custom property (`--x: red`) can't be *tweened* — the browser has no type information, so it hard-swaps at the keyframe boundary. Registering it via `@property` with `syntax: "<color>"` tells the engine "this is a colour, interpolate it," which is exactly the dimmer behaviour we want.

```css
@property --sky-top     { syntax: "<color>";  inherits: true; initial-value: #0F0E0B; }
@property --sky-horizon { syntax: "<color>";  inherits: true; initial-value: #21303F; }
@property --dune-fill   { syntax: "<color>";  inherits: true; initial-value: #2B271F; }
@property --star-opacity{ syntax: "<number>"; inherits: true; initial-value: 1; }
```

### 4.2 Drive them off the page scroll

```css
@keyframes sky-journey {
  0%   { --sky-top: var(--scene-night-zenith);
         --sky-horizon: var(--scene-night-horizon);
         --dune-fill: var(--scene-night-dune);
         --star-opacity: 1; }
  45%  { --sky-top: var(--scene-dawn-zenith);
         --sky-horizon: var(--scene-dawn-horizon);
         --dune-fill: var(--scene-dawn-dune);
         --star-opacity: 0; }
  100% { --sky-top: var(--scene-day-zenith);
         --sky-horizon: var(--scene-day-horizon);
         --dune-fill: var(--scene-day-dune);
         --star-opacity: 0; }
}

.scene {
  position: fixed; inset: 0; z-index: -1;
  pointer-events: none; overflow: hidden;
  contain: strict;                 /* isolate: repaint stays inside this layer */
  animation: sky-journey linear both;
  animation-timeline: scroll(root block);   /* progress = document vertical scroll */
}
```

`scroll(root block)` binds the animation's 0→100% to the root scroller's top→bottom. No JS, no scroll listener, no jank from main-thread handlers — the compositor owns it.

> Interpolating a registered `<color>` custom property whose keyframe value is itself a `var()` is fine in Chromium: the `var()` resolves to a concrete colour, then the two concrete colours are tweened. If a future target balks, inline the literal hex (the comments in §2 give the exact values).

### 4.3 Non-Chromium fallback (optional, for parity outside the extension)

If this CSS is ever reused on a page that must support engines without `animation-timeline`, gate a JS driver behind a feature query. It writes a single `--sky-progress: 0→1` on `:root` from a `requestAnimationFrame` loop, and the colours come from `color-mix()` instead of keyframes:

```css
@supports not (animation-timeline: scroll()) {
  .scene__sky {
    background: linear-gradient(to bottom,
      color-mix(in oklab, var(--scene-day-zenith)  calc(var(--sky-progress) * 100%), var(--scene-night-zenith)),
      color-mix(in oklab, var(--scene-day-horizon) calc(var(--sky-progress) * 100%), var(--scene-night-horizon)) 80%);
  }
}
```
```js
// only attach if the CSS feature is absent
if (!CSS.supports('animation-timeline: scroll()')) {
  let ticking = false;
  const root = document.documentElement;
  addEventListener('scroll', () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => {
      const max = root.scrollHeight - root.clientHeight;
      root.style.setProperty('--sky-progress', max ? (root.scrollTop / max).toFixed(4) : 0);
      ticking = false;
    });
  }, { passive: true });
}
```
> Interpolate in `oklab`, not `srgb` — sRGB interpolation muddies the amber→sand transition through a grey mid-tone; `oklab` keeps the warmth. This applies to the `color-mix` path; the `@property` path already interpolates in a perceptual space by default for colours.

---

## 5. Per-layer implementation

### 5.1 Sky — `.scene__sky`

A single vertical gradient using the two animated colours. The horizon sits low (~78%) so the dunes have room beneath.

```css
.scene__sky {
  position: absolute; inset: 0;
  background: linear-gradient(to bottom,
    var(--sky-top)     0%,
    var(--sky-top)     42%,
    var(--sky-horizon) 78%,
    var(--sky-horizon) 100%);
  will-change: background;   /* this layer repaints each frame; keep it alone on its own layer */
}
```

### 5.2 Star field — `.scene__stars`

> **Analogy — one bulb, many reflections.** Rather than N DOM nodes, tile a handful of tiny radial-gradient dots. The layer is static; only its *opacity* animates (1 → 0 by dawn), so it never triggers layout.

```css
.scene__stars {
  position: absolute; inset: 0;
  opacity: var(--star-opacity);
  background-image:
    radial-gradient(1.5px 1.5px at 12% 18%, var(--scene-star), transparent 60%),
    radial-gradient(1px   1px   at 34% 42%, var(--scene-star), transparent 60%),
    radial-gradient(1px   1px   at 58% 12%, var(--scene-star), transparent 60%),
    radial-gradient(1.5px 1.5px at 72% 30%, var(--scene-star), transparent 60%),
    radial-gradient(1px   1px   at 88% 22%, var(--scene-star), transparent 60%),
    radial-gradient(1px   1px   at 46% 8%,  var(--scene-star), transparent 60%);
  background-repeat: no-repeat;
}
```
Add ~20–40 stops for density, weighted to the upper 60% of the viewport (none below the horizon). A *subtle* twinkle (opacity 0.6↔1 on a slow `ease-in-out` alternate loop, document timeline) is allowed but must be gated by reduced-motion (§9). Keep amplitude low — twinkle is the kind of scattered effect the design guidance warns reads as AI-generated if overdone.

### 5.3 Moon & sun — `.scene__moon`, `.scene__sun`

Two discs, each keyed to one half of the journey. The moon owns the first half (high → set), the sun owns the second (rise → high). Both move with `transform` + `opacity` only, so they composite cheaply and parallax for free.

```css
.scene__moon, .scene__sun {
  position: absolute; left: 62%;
  width: clamp(48px, 8vw, 96px); aspect-ratio: 1; border-radius: 50%;
  animation: linear both;
  animation-timeline: scroll(root block);
}
.scene__moon {
  top: 12%;
  background: radial-gradient(circle at 38% 38%, var(--scene-moon), transparent 72%);
  box-shadow: 0 0 40px 8px color-mix(in oklab, var(--scene-moon) 40%, transparent);
  animation-name: moon-set;
}
.scene__sun {
  top: 22%; left: 30%;
  background: radial-gradient(circle at 50% 50%, #fff 4%, var(--scene-sun) 46%, transparent 72%);
  box-shadow: 0 0 60px 14px color-mix(in oklab, var(--scene-dawn-glow) 50%, transparent);
  animation-name: sun-rise;
}
@keyframes moon-set {   /* fades and sinks through the first ~half */
  0%   { transform: translateY(0);     opacity: 1; }
  48%  { transform: translateY(34vh);  opacity: 0; }
  100% { transform: translateY(34vh);  opacity: 0; }
}
@keyframes sun-rise {   /* hidden below, then climbs into the day sky */
  0%   { transform: translateY(40vh);  opacity: 0; }
  46%  { transform: translateY(38vh);  opacity: 0; }
  100% { transform: translateY(-6vh);  opacity: 1; }
}
```

### 5.4 Dunes — `.scene__dunes-far`, `.scene__dunes-near`

Inline SVG paths anchored to the bottom. Two ridges at different heights that translate at different rates = parallax depth. Fill uses the animated `--dune-fill` (far ridge) and a slightly darker mix (near ridge) so the foreground stays grounded.

```css
.scene__dunes-far, .scene__dunes-near {
  position: absolute; left: 0; right: 0; bottom: 0;
  animation: linear both; animation-timeline: scroll(root block);
}
.scene__dunes-far  { height: 34vh; animation-name: parallax-far; }
.scene__dunes-near { height: 22vh; animation-name: parallax-near; }
.scene__dunes-far  svg path { fill: var(--dune-fill); }
.scene__dunes-near svg path { fill: color-mix(in oklab, var(--dune-fill) 82%, #000 18%); }

@keyframes parallax-far  { from { transform: translateY(4vh); } to { transform: translateY(0); } }
@keyframes parallax-near { from { transform: translateY(8vh); } to { transform: translateY(0); } }
```
> Author the SVG paths as smooth rolling curves (cubic béziers), not jagged mountains — dunes read by their soft crest. Two or three crests per ridge is plenty. Give the near ridge a taller, closer crest and the far ridge a lower, gentler one.

### 5.5 Haze — `.scene__haze`

A whisper-thin veil that lifts toward the horizon, sells atmospheric depth, and softens the seam where sky meets dune. Pure opacity animation.

```css
.scene__haze {
  position: absolute; inset: 0;
  background: linear-gradient(to top,
    color-mix(in oklab, var(--sky-horizon) 45%, transparent) 0%,
    transparent 30%);
  opacity: 0.6;
}
```

---

## 6. Motion budget (parallax rates, per layer)

Depth is faked by *rate*, not by any 3D. Rule: nearer = moves more.

```
layer            parallax on scroll     feel
────────────────────────────────────────────────────────
stars            none (opacity only)    infinitely far
sky gradient     none (colour only)     the dome itself
far dunes        slow  (4vh travel)     distant
moon / sun       arc   (translateY)     mid-distance
near dunes       fast  (8vh travel)     underfoot
haze             none (opacity)         the air between
```
Keep total travel small (≤ 8vh). Big parallax on a backdrop fights the reader's own scroll and induces the seasick feeling.

---

## 7. Theme integration

The app already ships light + dark (`prefers-color-scheme` and `[data-theme="light"]`). The scene is a dark→light journey, which is coherent in **light theme** but can end on daylight-bright sand *behind* a dark UI, which jars.

**Resolution:** because the scene's *night* end is drawn from dark tokens and its *day* end from light tokens, only the day end needs re-tuning for dark theme. Override it to a **moonlit** dune so the dark-theme journey is "deep night → predawn → moonlit dune" and never reaches full daylight:

```css
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --scene-day-zenith:  #2B271F; /* = dark --panel: sky stays nocturnal          */
    --scene-day-horizon: #4A4334; /* = dark --border-strong: faint pre-dawn band  */
    --scene-day-dune:    #3A3428; /* = dark --border: dune under moonlight         */
    --scene-day-ridge:   #4A4334;
    --scene-sun:         #7FA9D6; /* the "sun" reads as a low moon                 */
    --scene-dawn-horizon:#5A4A28; /* mute the amber so dawn is a hush, not a blaze */
  }
}
```
No keyframe or structural change — the endpoints re-derive, the machinery is identical. This is the payoff of deriving every scene colour from a base token.

---

## 8. Content sitting over the scene

The safety net: **all working UI lives on opaque `--card` / `--panel` surfaces and stays fully readable at every scroll position.** The scene is atmosphere in the gutters, not a background for body text.

Three deliberate exceptions where the sky is *meant* to show:

1. **Hero / top region.** No card here — the page title sits directly on the night sky. This is the "hero as thesis" moment: the most characteristic frame (a starlit Arabian sky) is what the user meets first. Give hero text a legibility floor with a soft scrim, since the mid-scroll amber band is the one zone where contrast against light text gets thin:
   ```css
   .hero__title { color: var(--scene-star); text-shadow: 0 1px 12px rgba(0,0,0,.45); }
   ```
2. **Top bar.** Make it translucent so the sky bleeds through, rather than a solid `--panel` slab:
   ```css
   .topbar {
     background: color-mix(in oklab, var(--panel) 72%, transparent);
     backdrop-filter: blur(10px) saturate(1.1);
     border-bottom: 1px solid var(--border);
   }
   ```
3. **Page gutters.** The central content column is capped in width; the scene lives in the margins on wide viewports. That is where the dunes and celestial bodies are actually seen while working.

Everything else — message bubbles, rails, the ingestion funnel cards, upload/status chips — keeps its opaque token surface. Don't let the atmosphere cost readability.

---

## 9. Accessibility

```css
@media (prefers-reduced-motion: reduce) {
  .scene { animation: none; }                      /* freeze the journey       */
  .scene__moon, .scene__sun,
  .scene__dunes-far, .scene__dunes-near { animation: none; }
  .scene__stars { animation: none; }               /* no twinkle               */
  .scene__sky {                                     /* pin to a calm dawn state */
    background: linear-gradient(to bottom,
      var(--scene-dawn-zenith) 0%,
      var(--scene-dawn-horizon) 78%);
  }
}
```
Freeze to a single settled state rather than removing the backdrop — the atmosphere stays, the scroll-linked change (which can disorient) goes. Keep the sun visible and the moon hidden in this frozen state so the page still reads as daytime.

---

## 10. Performance notes for the agent

- **One repainting layer, isolated.** `.scene__sky` is the only element whose *paint* changes per frame (the animated colour). `contain: strict` on `.scene` and `will-change: background` on `.scene__sky` keep that repaint off everything else. Do **not** stack blurred layers on top of the animating gradient.
- **Everything that moves, moves via `transform`/`opacity`.** Moon, sun, dunes, stars — compositor-only, no layout, no reflow. Never animate `top`, `height`, or `background-position` on these.
- **No scroll listeners in the Chromium path.** `animation-timeline: scroll()` runs off the main thread. The JS fallback in §4.3 only attaches when the feature is absent, and it is rAF-throttled to one write per frame.
- **Star field is static.** Only its opacity animates; the radial-gradient background is painted once.
- **Watch the `backdrop-filter` cost.** The translucent top bar (§8) blurs whatever is behind it every frame. One such element is fine; don't multiply them.

---

## 11. Acceptance checklist

- [ ] `.scene` is `position: fixed; inset: 0; z-index: -1; pointer-events: none;` and the app root background is transparent.
- [ ] Every scene colour resolves from a base token (no new raw hex outside the §2 block and its §7 dark override).
- [ ] At scroll 0% the sky is deep night with slate horizon, moon high, stars visible; at 100% it's warm-paper sky, sand dunes, sun risen, stars gone.
- [ ] Dawn amber band resolves near 45%, before the page midpoint.
- [ ] Light theme completes the full night→day journey; dark theme ends on a moonlit dune, never bright daylight.
- [ ] All working UI is on opaque surfaces and readable at every scroll offset; only hero, top bar, and gutters expose the sky.
- [ ] `prefers-reduced-motion: reduce` freezes the scene to a calm daytime state with no parallax or twinkle.
- [ ] No main-thread scroll handler runs in Chromium; JS fallback attaches only via `@supports not (...)`.
- [ ] Colour interpolation reads warm through the transition (no grey mid-tone) — verify the amber→sand hand-off.
