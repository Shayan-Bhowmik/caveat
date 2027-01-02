# Caveat website: design

Decided by Shayan on 30 December 2026. It replaces the first design, which is at the end of this file. **The built pages in `web/` are the reference.** New pages use its styles in `web/app/globals.css`.

The style follows the Framer template "Lume Stitches" by Jitu Raut: huge headlines, white cards on grey, a black menu tab and knitted characters. **Only the style is a reference.** No text or code of the template is used, and nothing of it may be added. The hero picture was supplied by Shayan, who confirmed on 30 December 2026 that they have the rights to publish it.

## Rules
- **In results, red still means broken**: a failed run, a guilty edit, a blocked result, a missed break or a false alarm. A chart, table or status never uses red for anything else, and always says it in words too
- Bright red is also the accent, as in the template: the menu button, the main buttons, the current step of the tour and the closing headline
- Colours are strong, not pastel. Cards get a gradient from a helper's colour to light grey. Good results are green
- Every number comes from `bench/results/` through a script. No invented customers, quotes or prices
- Light theme only

## The helpers
| Helper | Shape | Job |
| --- | --- | --- |
| Record | Pink-violet arch of padded ribs, with an edge strip | Saves real runs |
| Replay | Sage quilted pyramid | Gives the same answers again |
| Compare | Yellow knitted toy with a head, two arms and two feet | Finds the first difference |
| Blame | Blue leather column with a slanted strap and a flap | Finds the guilty edit |
| Decide | Red felt wrapped around a camera eye | Pass, Block or Unsure |

Outside the hero they are modelled in our own code, from five pictures that Shayan supplied on 30 December 2026.

The hero is a picture in layers: each helper, its eyes, and a flowering branch in front of the feet (`web/public/crew/scene`, placed by `web/lib/crew.ts`). The background is warm paper, `#fdf9f7`. The layers come from a picture 1,012 pixels wide, enlarged twice, so on wide or very sharp screens they look a little soft. On a phone the whole scene fits the screen. The mossy hills by the questions and in the footer are made in code (`web/lib/hill.ts`).

A sixth one, the small grey robot, is the agent that is being tested. It is red and falls over when it is broken.

The models are in `web/lib/characters.ts`. The page shows pictures of them from `web/public/crew`, made by `node scripts/stills.mjs` in `web/`. Run it again after a change to a character.

## Look
| Use | Value |
| --- | --- |
| Text, menu | `#1d1d1d` |
| Accent | `#fc413d`, on buttons a gradient from `#f4433d` to `#b3191a` |
| Good | `#2f7d27` |
| Helpers | `#b981c4`, `#7c805a`, `#ffac16`, `#1e4183`, `#c01613`. Dots and cards use brighter versions, in `globals.css` |
| Secondary text | `#66676b` |
| Secondary and red text on coloured cards | `#48494d` and `#ab170f`, so that it stays readable |
| Cards | `#fbfbfb`, corners up to 52 px |
| Page behind the cards | `#e3e3e4` |
| Fault | `#d3241a`, with `#fdf0ee` behind it |

- Inter for everything, Geist Mono for code and run data
- Headlines: weight 750, letter spacing -0.055em, up to 136 px. The closing headline is in capitals and fills the width
- Buttons look like sewn-on patches, with a dashed seam

## Account page
- Same head and grey cards as Get started. The only new parts are a text field, a list with underlined "Remove" buttons and a white question box
- Problems are written in the fault red, in words

## Dashboard
- Same head, grey cards and round filter buttons as the other pages. New are the project cards, the column chart, the list with underlined actions and a white message that floats at the bottom
- Passed is black, blocked is red and unsure is an empty outline, always with the word. Black instead of green, so that it can be told from red without seeing colours

## Shared reports
- The viewer keeps its own quiet layout, with the site's font and bold headlines. It sits in one white card between the menu and the footer

## Motion
- The helpers sway, blink, lean towards the cursor and introduce themselves. They don't turn or hop. Their speech bubbles open over the leaves, on a phone in the free space above them, and never cover text
- Cards and helpers come up while scrolling. Small movements may bounce a little
- With reduced motion, everything stands still

# The first design (not used any more)
`index.html`, `style.css`, `scene.js`, `app.js` and the posters in this folder belong to it. It is still useful for the content of the other pages.

Approved 24 December 2026, replaced on 30 December 2026.

Open `index.html` through a local web server to see it (`python -m http.server`, then the address it prints). It loads fonts and libraries from the internet.

### The one rule
White, graphite and silver everywhere. **Red appears only on what broke**: a failed run, a guilty line, a blocked result, a missed break or a false alarm. Never use red for buttons, links or decoration, and never add a second accent colour. Light theme only.

### Colours
| Use | Value |
| --- | --- |
| Text, main buttons | `#0d0e11` |
| Data marks | `#14161a` |
| Secondary text | `#5f646d` |
| Lines | `#e3e5e9` |
| Grey sections | `#f5f6f7` |
| Background | `#ffffff` |
| Fault | `#d3241a`, with `#fdf0ee` behind it |

### Type
- Geist for everything, Geist Mono for code, commands and run data only
- Headings weight 500, letter spacing about -0.045em, sentence case
- Page titles 42 to 88 px (home 46 to 112 px), section titles 32 to 58 px, body 17 px

### Pages
| Page | Centrepiece |
| --- | --- |
| Product | Line field hero, then the app window that works through one case on scroll |
| How it works | 3D stack that separates into five layers, then the luck chart |
| Playground | Six edits to switch, 20 runs reacting, "Find the cause" |
| Benchmark | Three large numbers, 60 changes that re-sort, comparison chart |
| Get started | Terminal that plays the setup, with a slider |

### Motion
- Motion must explain something. No decoration that only moves
- 3D in two places only: the hero lines and the stack
- Slow, smooth easing (`cubic-bezier(.16, 1, .3, 1)`). No bounce
- Respect reduced motion, and show the still pictures when 3D isn't available

### Before launch
- **Every number is a sample.** Replace them with results from the benchmark files, and show "not measured yet" until those exist
- The Playground is simulated. Replace it with real recorded runs, labelled as recorded
- Replace the example conversation and commands if the real tool differs
- Remove the mock-up note in the footer
- Not checked yet: smoothness on real phones and laptops, screen readers, Safari and Firefox

### Files
| File | Contents |
| --- | --- |
| `index.html` | All five pages and the text |
| `style.css` | Colours, type and layout |
| `scene.js` | The two 3D scenes |
| `app.js` | Page behaviour, charts and the simulated data |
| `poster.jpg`, `poster2.jpg` | Still pictures for when 3D can't run |

Libraries: Three.js 0.160.0, GSAP 3.15.1 (ScrollTrigger, SplitText), Lenis 1.3.32.
