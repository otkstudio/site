# How this site is built

A static portfolio on GitHub Pages. `index.html` is the whole site: markup, CSS and JS in one file.
Everything here is intentional. If something looks odd (the bare `theme` attribute, `<tt>`, base64 blobs, `references.html` as an independent
fork), assume it was chosen and ask before "fixing" it. Only glaring mistakes are mistakes.

## What this code is for

Three goals, in tension with nothing else:

1. **Independence.** No build tools, no dependencies, no generated code. What is in the repo is
   what the browser receives.
2. **Eternal.** Native HTML, CSS and JS that will always render. Nothing to rot, upgrade or migrate.
3. **Easy to maintain.** Adding a slide is setting attributes. The code explains its own
   constraints.

And one obsession that shapes every decision: **performance and quality, both at the maximum.**
The site should feel like magic: instant first paint, instant navigation, perfect pixels. Every
choice comes from knowing exactly what the browser and server do to fetch, parse, paint and
decode, and removing each avoidable step. Never trade quality for bytes or bytes for convenience;
find the technique that gives both.

**Design and code are one activity.** The author is a designer and an engineer and does not
design first and code second. The design is shaped by what the platform does best, and the code
is shaped to serve the design. So when a design idea would cost a request, a layout pass or a
line of JS, the right move is often to propose a different design that the platform gives for
free, not to implement the costly one faithfully. Likewise, never simplify the visual result to
make the code easier without saying so.

## These principles are not negotiable

Everything in this file is binding for every change to this site, however small.

- **Consider them every time.** Check each change against the principles and the questions under
  "Before changing anything, ask" before writing it, not after.
- **Scrutinise anything that could jeopardise them.** A change that adds a request, a dependency,
  bytes to the first flights, JS that CSS could replace, a layout-triggering animation, or code
  that native elements already provide is suspect by default. The burden of proof is on the
  change.
- **The likely outcome is to abandon it.** If a feature or approach can't be done within the
  principles, the default is not to do it, or to find a different design that can. Do not
  implement a compromise quietly.
- **Say so before acting.** When a request conflicts with a principle, stop and name the conflict
  and the cost, then propose the alternative. Only the author can decide to make an exception,
  and an exception is recorded here with its reason.

## Principles

### 1. Every request and every byte is deliberate

Think in terms of the wire: what does the browser ask for, when, at what priority, and could that
round trip not exist?

- **One document paints the page.** CSS and JS are inline, so there is no second fetch before
  first render. Never add an external stylesheet or script.
- **Inlining is a budget, not a default.** The HTML must stay small enough to arrive fast, so
  only what the very first paint needs goes inline. Everything else is a later request, timed
  for when it is needed. Basel Grotesk (the about text, outside the first view) is the model
  case: external and preloaded, not inlined. Before inlining anything, ask whether the first
  paint is worse without it.
- **Inline what first paint needs.** The UI font (Berkeley Mono) is a base64 `@font-face`, so
  chrome text never waits on a font request. The logo is an inline indexed PNG. If a still leads,
  its SVG is inlined as a URL-encoded data URI in both `<source>`s; if a video leads, its poster
  through `data-poster`. `./first_paint.py` does both and checks the budget. The Timisola
  Shasanya film leads the site this way with one difference: its opening frame is a photograph,
  far too big to inline, so its poster is drawn instead. `content/timisola_shasanya/<desktop|mobile>/timisola_shasanya.svg`
  is the ceiling's average colour with the wordmark exactly where the film has it, written in the
  slide as an ordinary `<picture>` inside the `.video` and inlined by `./first_paint.py` like any
  still. The film fades in over it. (2026-11-30, the author's choice, so that every project ends
  on its concept.)
- **Fonts are subset to the glyphs used.** `fonts/prepare_font.py` cuts each font to its own
  list (`fonts/glyphs_<font>.txt`; never share one, a change for one font would resize another),
  drops hinting, desubroutinizes, keeps only `kern,liga`, and prints the data URI
  (51 KB OTF → 4.7 KB WOFF2). The two Basel Grotesk files are about 7 KB each.
- **Nothing is fetched until it is about to be seen.** Off-screen slides sit at `left: 200vw`, so
  the browser never requests their images. Thumbnails are `loading="lazy"`.
- **Preload exactly the neighbours, in CSS.** `:has()` rules move the previous and next slide's
  `.content` to `left: 0` (still `visibility: hidden`), which is what makes the browser fetch
  them. No `loading="eager"`, no
  `<link rel=preload>` per slide, no JS.
- **Neighbours never compete with the current slide.** Slide images carry `fetchpriority="low"`.
- **One video exists at a time.** JS creates the `<video>` when its slide is half visible and, on
  exit, pauses it, removes `src`, calls `load()` and removes the node, releasing the decoder and
  the connection. On mobile it waits 200 ms first, so a fast scroll requests nothing.
- **One URL per video, chosen up front.** `canPlayType` picks H.265 (`hvc1`), then VP9, then
  H.264, and the width is picked from `innerWidth × devicePixelRatio`. No `<source>` list for the
  browser to probe.
- **The poster matches the video.** Same width rung, same framing; the video fades in on
  `playing` over the poster, so there is never a blank frame or a size jump.
- **Shared assets load once.** iPhone chassis and shadow PNGs are CSS backgrounds on
  pseudo-elements, one per model, cached across every slide. Per slide, only the screen recording
  and its poster go over the wire.
- **Third parties are not allowed to block.** The only one is Fathom, with `defer`.

### 2. Perfect pixels, exactly the device's pixels

- Stills and posters are **lossless WebP**, Lanczos-downscaled, metadata stripped. Vector work
  ships as SVG.
- The desktop `srcset` ladder is real Mac panels at 2x (see `compress.sh`), so the browser picks
  a file that maps 1:1 to the screen: no resampling, no wasted bytes.
- Video is CRF 19 / 22 / 29 (H.264 / H.265 / VP9), preset `slow`, no audio track, `faststart`
  so playback begins before the file finishes downloading.
- Device recordings are encoded at native resolution only and are never upscaled. The CSS cap
  (`--max-h`) and the JS framing picker degrade the framing before rendering past source pixels.
- Thumbnails are the one lossy asset: 600 px (200 CSS px × 3x), quality 85.

### 3. Less but better code: let native elements hold the state

Native elements that already have state (radio inputs, checkboxes, `<details>`, `<dialog>`,
`:target`, `:focus`) come with logic the browser has written, tested and optimised: mutual
exclusion, click and label handling, focus, accessibility. Using them means that logic is
inherited, not written. Every line not written is a line that can't break, doesn't ship and
never needs maintaining.

- Before writing any state logic, find the native element that already has that state and
  build on it. A radio group is the carousel's "exactly one slide active" for free.
- Reaching for JS to track state is a sign the wrong element was chosen.
- Measure a change by what it removes as much as by what it adds. Prefer the solution with
  less code, provided it is also the clearer one.

### 4. The browser can paint without running anything

- State lives in the DOM (radio inputs inside labels) and CSS reads it with `:has(input:checked)`.
  Slide visibility, prev/next zones, theme and preload are all selectors.
- There is no moment where the DOM loads and JS then rewrites it. The first slide is `checked`
  in the markup.
- JS never toggles classes or styles to show, hide or move UI.

### 5. JS only for what CSS cannot do

- Current JS: video source choice and lifecycle, keyboard navigation, the iPhone framing picker.
- New JS needs a stated reason CSS can't do it, written in a comment.
- JS reads its constants from CSS custom properties. A number never lives in two places.

### 6. Authoring is declarative

- A slide, a project or a phone composition is added with attributes and classes, never new CSS.
- Variant classes only set custom properties. Numeric knobs are typed with `@property`.
- `--accent-color` is the single theme primitive.

### 7. Explicit and simple over clever

- The carousel is one linear list: previous and next, nothing else. A second navigation axis
  (the old up/down groups with a thumbnail rail) was removed because it confused people and cost
  a fifth of the stylesheet. Do not reintroduce hierarchy in the navigation.
- A single `:has()` per selector with `input:checked` as its final term. No nested `:has()`.
- Repetition is fine. Indirection, generators and abstractions are not.

### 8. Comments carry the why

- Explain the platform constraint, the contract, where a tuned number came from, and how to
  extend. Do not narrate what the code does.
- Tuned values (for example `--screen-inset-*`) are calibrated by eye against real output. Do not
  re-derive them from source measurements.

### 9. Subtract when replacing

Remove the old path, flag or asset in the same change. No commented-out leftovers, except slides
deliberately parked in `<!-- -->`.

## From first byte to pixels

How the browser gets from a URL to a painted frame, and the rule each stage imposes here.
Numbers were measured on 2026-11-30; re-measure before relying on them.

### Stage 1: connection and time to first byte

DNS, TCP and TLS happen before the server sees a request. GitHub Pages serves from a CDN edge
over HTTP/2 with gzip (no brotli) and `cache-control: max-age=600`. Warm TTFB measured 30–45 ms.
The server is not ours to tune, so TTFB is protected by what we don't do:

- **No redirects.** Every link and canonical URL points at the final URL. A redirect is a full
  extra round trip before the first byte.
- **One origin.** Each new origin costs its own DNS, TCP and TLS. Fathom is the only other one
  and it is deferred. Never add a font CDN, script CDN or embed.
- **Static only.** Nothing is computed per request, so the edge always answers from cache.

### Stage 2: the first flights of data

A new TCP connection may only send about 10 packets (roughly 14 KB compressed) before waiting
for the browser to acknowledge; then the window doubles. So compressed size maps to round trips:
about 14 KB arrives in the first flight, about 43 KB by the end of the second. CDNs sometimes
tune this window, so treat these as budgets, not guarantees.

- **The HTML is 28.3 KB gzipped**: the whole page lands in two flights, with about
  15 KB of headroom. Crossing that line costs every first visitor a round trip.
- **`<head>` plus all CSS is 12.0 KB gzipped**, 2 KB inside the first flight.
- **Order in the file is order on the wire.** The parser paints what it has. What the first
  paint needs goes early in the document; nothing unused goes before it.
- **Base64 defeats gzip.** It adds a third to the raw size and scrambles repetition, so the
  compressor finds little. Use it only for binary that is already compressed (WOFF2, PNG, WebP).
  For text formats such as SVG, a URL-encoded data URI (`data:image/svg+xml,%3Csvg…`) keeps the
  text compressible: the first slide's SVGs gzip to 4.2 KB each URL-encoded and 6.5 KB as base64.
  For binary the reverse holds: the inline font is 4.8 KB gzipped as base64 and 6.4 KB
  URL-encoded.
- **Comments ship.** Anything commented out in the HTML still travels and still costs a flight.
  A parked slide must not contain inline data.

### Stage 3: parse, style, first paint

The parser builds the DOM as bytes arrive. Rendering is blocked by CSS it hasn't finished
reading and by any synchronous script it meets. Fonts block text, not layout.

- Inline CSS in `<head>` means styles are ready the moment they are parsed. No stylesheet fetch.
- No script may sit above the content. The inline script is the last thing in `<body>`;
  third-party script is `defer`.
- The UI font is inline, so chrome text paints in its real face on the first frame, with no
  swap. Any font needed in the first view must be inline; any other font must not be.
- The first slide's content is in the document, so first paint is also the complete paint.
- Every box has its size from CSS (`aspect-ratio`, viewport units) before its media arrives.
  Nothing may shift when an image or video loads.

### Stage 4: every frame after that

Each frame runs up to four steps: **style → layout → paint → composite**. A change enters at the
step its property belongs to and runs every step after it.

- **Composite only** (GPU, off the main thread): `transform`, `scale`, `opacity`, and `filter`.
- **Paint, then composite:** `color`, `background`, `box-shadow`, `visibility`, `clip-path`.
- **Layout, paint, composite:** `left`, `top`, `width`, `height`, `margin`, `padding`, `font-size`,
  anything that moves or resizes a box.

Rules:

- **Anything that moves over time uses composite-only properties.** Every `transition` and
  `animation` in the file is on `opacity`, `transform`, `scale` or `filter`. Keep it that way.
- **Instant state changes may use layout properties, once.** Changing slide flips `left` and
  `visibility` with no transition: one layout, one paint, done. Never put a transition on a
  layout or paint property.
- **Expensive paint is static paint.** `box-shadow`, `mask-image` and `clip-path` are fine on
  elements that don't animate; they are painted once and reused as a texture.
- **No blanket `will-change`.** Each promoted layer costs GPU memory. The browser promotes
  elements with a running transform or opacity transition by itself.
- **JS must not force layout in a loop.** Reading geometry (`getComputedStyle`, `offsetWidth`,
  `getBoundingClientRect`) after writing styles forces a synchronous layout. Read first, then
  write. The framing picker reads once at init and on resize.
- **Video is decoded by hardware.** That is why codec choice matters past file size: H.265 on
  Apple hardware and H.264 everywhere decode on the GPU.

## Adding a slide

Inside `#carousel`, in this order:

```html
<label theme="light|dark">
  <input type="radio" name="item" />
  <div class="incrementor"></div>
  <div class="information">
    <tt>Identity design for Rain, 2026</tt>
  </div>
  <div class="tab">
    <img loading="lazy" alt="… Thumbnail" src="./content/<slug>/<desktop|device>/<slug>-thumb.webp" />
    <div></div>
  </div>
  <div class="content">…</div>
</label>
```

- `theme` names the chrome colour, not the background: `light` is white chrome on dark content.
- There is no grouping, in the markup or the CSS. Slides of one project are simply adjacent and
  share the same caption. A project can have any number of slides.
- The caption is one line: the description, then the year.
- Exactly one input in the page is `checked`.

Content, by type:

- **Still:** `<picture>` with a `media="(max-width: 1080px)"` mobile `<source>`, a desktop
  `<source>` carrying the full width ladder, and `<img class="cover" fetchpriority="low" alt="…" />`
  with no `src`.
- **Full-bleed video:** `<div class="video cover" data-src="<slug>"><img /></div>`
- **Browser recording:** `<div class="video device" data-src="<slug>" data-source-w="…" data-source-h="…"><img /></div>`
- **Concept text:** `<div class="concept"><p>…</p></div>`. One short lowercase paragraph in normal
  sentences, about 20 to 25 words; the lines break by themselves. It is the last slide of its
  project, after the work. The slide's `theme` sets the colours;
  `class="concept grey"` gives a mid grey. Plain text set in Basel Grotesk Tight
  (a file, not inline: no concept is in the first view),
  a cut with the tight spacing built into the font by `fonts/tighten_font.py` (glyphs in
  `fonts/glyphs_basel_grotesk_tight.txt`, hand kerning in `fonts/kerning_pairs.txt`, which also holds the rebuild
  command). Never tighten with `letter-spacing` or spans; retune the font.
- **iPhone:** `<div class="[video] device app iphoneair|iphone13mini|iphone16pro [top|bottom] [zoom-75|zoom-50]" data-source-w="…">`
- Never write a `<video>` tag. JS creates and destroys them.

If the new slide becomes the first slide, run `./first_paint.py`. It inlines the slide's SVG as a
URL-encoded data URI (or a video's poster as `data-poster`), reports the budget, and refuses to
write a page that goes over it. Move the old first slide's inline data back to file paths.

**A video only leads if its first frame is art-directed to be minimal.** The inline poster is the
first paint, so the opening frame is designed for it: flat colour and simple shapes compress to a
few hundred bytes (the Rain identity poster is about 120 bytes; the old Specter one was a black
field with one white shape). A busy first frame cannot be inlined within budget. Do not downscale
or degrade a poster to make it fit; change which slide leads, or redesign the opening frame. This
is the design-and-code rule in practice: the first frame is chosen for what the wire can carry.

## Media pipeline

1. Put sources in `src/<slug>/` as `desktop.*`, `mobile.*`, `device.*` (sizes are listed in the
   header of `compress.sh`). Slugs are snake_case: `<project>_<kind>[_<detail>]`.
2. Run `./compress.sh <slug>`. It skips existing outputs unless `--force`.
3. **Run one encode at a time.** Parallel runs corrupt output.
4. Quality settings live in `compress.config.sh`. Do not edit `compress.sh` for tuning.
5. Device-only video slides need an explicit `thumbnail.png` in the source folder.
6. Output paths are derivable and the JS depends on them:
   `content/<slug>/<desktop|mobile|device>/<slug>-<W>w[-h264|-h265|-poster].<ext>`
7. The references library uses the same script with
   `--src-root=references/src --out-root=references/content`.

## Before changing anything, ask

- Does this add a request, or move one earlier or later than it needs to be?
- Does this grow the HTML with something the first paint doesn't need?
- Is the HTML still under 43 KB gzipped, and `<head>` plus CSS under 14 KB?
  (`./first_paint.py --check`)
- Does anything animate a property that triggers layout or paint?
- Is there a different design that gets the same effect from the platform for free?
- Does this add work between receiving the HTML and painting it?
- Can CSS and the DOM express it without JS?
- Does any asset now render above or below 1:1 source pixels?
- Would this still render, unchanged, in twenty years?

## Do not

- Add a dependency, framework, build step, or external CSS/JS file.
- Add `loading="eager"`, per-slide preload links, or JS preloading.
- Toggle visual state from JS.
- Use lossy compression for stills or posters.
- Add a second navigation axis, thumbnails of other slides, or anything else on screen that is
  not the work, the logo, one caption line and the tab bar.
- Convert bare attributes to `data-*`, or replace `<tt>`.
- Run `compress.sh` in parallel.
