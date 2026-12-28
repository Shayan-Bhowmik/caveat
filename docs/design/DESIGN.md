# Caveat website: final design

Approved 24 December 2026. Build the real site to match this. Don't redesign it.

Open `index.html` through a local web server to see it (`python -m http.server`, then the address it prints). It loads fonts and libraries from the internet.

## The one rule
White, graphite and silver everywhere. **Red appears only on what broke**: a failed run, a guilty line, a blocked result, a missed break or a false alarm. Never use red for buttons, links or decoration, and never add a second accent colour. Light theme only.

## Colours
| Use | Value |
| --- | --- |
| Text, main buttons | `#0d0e11` |
| Data marks | `#14161a` |
| Secondary text | `#5f646d` |
| Lines | `#e3e5e9` |
| Grey sections | `#f5f6f7` |
| Background | `#ffffff` |
| Fault | `#d3241a`, with `#fdf0ee` behind it |

## Type
- Geist for everything, Geist Mono for code, commands and run data only
- Headings weight 500, letter spacing about -0.045em, sentence case
- Page titles 42 to 88 px (home 46 to 112 px), section titles 32 to 58 px, body 17 px

## Pages
| Page | Centrepiece |
| --- | --- |
| Product | Line field hero, then the app window that works through one case on scroll |
| How it works | 3D stack that separates into five layers, then the luck chart |
| Playground | Six edits to switch, 20 runs reacting, "Find the cause" |
| Benchmark | Three large numbers, 60 changes that re-sort, comparison chart |
| Get started | Terminal that plays the setup, with a slider |

## Motion
- Motion must explain something. No decoration that only moves
- 3D in two places only: the hero lines and the stack
- Slow, smooth easing (`cubic-bezier(.16, 1, .3, 1)`). No bounce
- Respect reduced motion, and show the still pictures when 3D isn't available

## Before launch
- **Every number is a sample.** Replace them with results from the benchmark files, and show "not measured yet" until those exist
- The Playground is simulated. Replace it with real recorded runs, labelled as recorded
- Replace the example conversation and commands if the real tool differs
- Remove the mock-up note in the footer
- Not checked yet: smoothness on real phones and laptops, screen readers, Safari and Firefox

## Files
| File | Contents |
| --- | --- |
| `index.html` | All five pages and the text |
| `style.css` | Colours, type and layout |
| `scene.js` | The two 3D scenes |
| `app.js` | Page behaviour, charts and the simulated data |
| `poster.jpg`, `poster2.jpg` | Still pictures for when 3D can't run |

Libraries: Three.js 0.160.0, GSAP 3.15.1 (ScrollTrigger, SplitText), Lenis 1.3.32.
