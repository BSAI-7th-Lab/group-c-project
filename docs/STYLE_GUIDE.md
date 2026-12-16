# Dashboard style guide (GC-17)

This guide records the visual language of the Margalla Wildfire Planner dashboard.
Every value here is taken from the shipped code: `frontend/css/style.css`,
`frontend/js/config.js` and the map layers in `frontend/js/app.js` / `map.js`.
If the Figma file and the code disagree, the code is the source of truth. Update
this file whenever you change a token.

## 1. Design principles

1. **The map is the product.** The map takes all the width except a fixed 320 px control panel.
   Chrome stays quiet (white, thin grey rules) so fire and routes stand out.
2. **Colour carries meaning, consistently.** Red-orange always means fire, green always
   means the park/vegetation, blue always means our response (routes, blocks, GWO).
   Never reuse these colours for decoration.
3. **Readable in a demo room.** Text meets WCAG AA contrast on its background. Status messages
   say what happened in plain words.

## 2. Colour tokens

Defined as CSS custom properties on `:root`.

| Token | Hex | Use | Contrast |
|---|---|---|---|
| `--ink` | `#1f2a24` | Body text, station markers | 14.8 : 1 on white |
| `--muted` | `#5b6b62` | Secondary text, hints, axis labels | 5.6 : 1 on white, 5.3 : 1 on `--bg` |
| `--line` | `#d7ded9` | Borders, dividers, table rules, chart grid | — (non-text) |
| `--bg` | `#f6f8f6` | Page background | — |
| `--panel` | `#ffffff` | Top bar, control panel, map overlays | — |
| `--accent` | `#b23a1e` | **Fire**: primary buttons, ignition marker, highlighted bars, compass head | 6.0 : 1 (white text on it) |
| `--forest` | `#2f6b45` | **Park**: title, section headings, park boundary line | 6.3 : 1 on white |
| `--pso` | `#b23a1e` | PSO series in charts (same as accent) | 6.0 : 1 |
| `--gwo` | `#1f6feb` | GWO series, focus rings, route and block colour | 4.6 : 1 on white |

### Status / feedback colours

| State | Background | Border | Text |
|---|---|---|---|
| Info (default) | `#f1f4f2` | — | `--ink` |
| Warning | `#fff6e5` | `#f0d39b` | `#7a5300` (6.4 : 1) |
| Error | `#fde8e4` | — | `#8a1f0b` (7.8 : 1) |
| Live API mode badge | `#e8f5ec` | `#a8d5b6` | `--forest` |
| Demo mode badge | `#fff6e5` | `#f0d39b` | `#7a5300` |

### Data colours

**Fire-risk ramp** (raster + legend): `rgb(255,245,190)` → `rgb(253,141,60)` → `rgb(189,0,38)`,
low to high. This is a sequential yellow-orange-red ramp. Do not use a rainbow.

**Fire state:** burning `rgb(255,120,0)`, burned `rgba(70,30,20,0.82)`.

**Response units** (`UNIT_COLOURS`, assigned in order to unit 1, 2, 3 …):

| # | Hex | White-label contrast |
|---|---|---|
| 1 | `#1f6feb` blue | 4.6 : 1 |
| 2 | `#8250df` purple | 5.1 : 1 |
| 3 | `#0f7b6c` teal | 5.2 : 1 |
| 4 | `#9a6700` amber | 4.9 : 1 |
| 5 | `#cf222e` red | 5.4 : 1 |
| 6 | `#57606a` grey | 6.4 : 1 |

> Unit 4 was `#bf8700` (3.1 : 1, below AA for the white number). It was darkened to `#9a6700`;
> the hue stays amber, so it is still distinct from the fire ramp and the other units.

## 3. Typography

- **Family:** `system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`. No web fonts, so the
  dashboard works offline at the demo.
- **Scale (px):** 18 (page title, `--forest`) · 13 (subtitle, section headings `h2`, labels) ·
  12 (status, hints, tables, readouts) · 11 (badges, legend, chart title) · 10 (chart ticks, compass N).
- **Weights:** 400 body, 600 buttons/headings/captions, 700 compass "N" and unit numbers.
- **Line height:** 1.4 for status text, browser default elsewhere.

## 4. Layout and spacing

- **Grid:** two columns: `1fr` map + `320px` panel. Top bar is about 50 px tall.
- **Breakpoint:** at `max-width: 800px` the panel stacks under a `60vh` map. Legend rows hide
  (only the risk ramp stays) and the subtitle hides.
- **Spacing steps:** 4 · 6 · 8 · 10 · 12 · 14 · 16 px. Panel padding is `14px 16px 24px`. Groups have
  `10px 0 14px` padding and are separated by a 1 px `--line` rule.
- **Radius:** 6 px (buttons, status, overlays), 10 px (badges), 2 px (swatches), 50 % (markers).
- **Elevation:** one shadow only, `0 1px 4px rgba(0,0,0,0.2)`, for floating map overlays
  (legend, wind compass) on a 94 % white background.

## 5. Components

| Component | Spec |
|---|---|
| **Primary button** | `--accent` fill, white 600 text, 9×10 px padding, radius 6, no border |
| **Secondary button** | White fill, `--accent` text and 1 px border |
| **Small button** | 5×10 px padding, 12 px text |
| **Disabled** | 45 % opacity, `not-allowed` cursor |
| **Focus** | 2 px `--gwo` outline, 2 px offset, on buttons, inputs and selects (`:focus-visible`) |
| **Inputs** | Native range/select at 100 % width; 13 px label above, 10 px top margin |
| **Checkbox row** | `label.check`: flex, 6 px gap |
| **Status box** | See status colours. Always write a full sentence. |
| **Mode badge** | Pill at the right of the top bar: "demo" (amber) or "api" (green) |
| **What to do box** | `#fff7f4` fill, 2 px `--accent` border, radius 8, 10×12 px padding, 15 px `--accent` heading, 13 px steps |
| **Start here / Standby tag** | White 700 11 px text on `--accent` / `--muted`, radius 4 |
| **Results table** | 12 px, full width, 1 px `--line` row rules, 9 px colour dot per unit |
| **Bar chart** | Bars `#c7cfca`, best bar `--accent`, note text `--forest` 600 |
| **Line chart** | 2 px lines, PSO `--pso`, GWO `--gwo`, grid `--line` |

## 6. Map symbology

| Feature | Style |
|---|---|
| Park boundary | `#2f6b45` line, weight 2, no fill |
| Risk / fire raster | Pixelated rendering (`image-rendering: pixelated`) so 100 m cells stay crisp |
| Ignition point | 18 px `--accent` circle, 3 px white ring + 2 px accent halo |
| Fire-front ring | `#b23a1e`, weight 2, dash `3 3`, 5 % fill |
| Fire station | 2 px square-ish `--ink` marker with white border |
| Response unit | 22 px circle in its unit colour, white bold number, white 2 px border |
| Start marker | 36 px pulsing ring, 3 px `--accent`, around the first unit, with a small "Start" tag above it. It does not pulse when the user prefers reduced motion |
| Route on roads | Unit colour, weight 4, solid, 90 % opacity |
| Route off-road (walking) | Unit colour, weight 3, dash `6 5` |
| Blocked cell (firebreak) | Unit colour, 1.5 px outline, 12 % fill |
| Wind compass | 54 px ring. The arrow's head is `--accent` and its tail is `--ink`; it rotates with a 0.2 s transition |

## 7. Writing

- Use sentence case for headings and buttons ("Run optimisation", not "RUN OPTIMISATION").
- Give units next to numbers: `ha`, `min`, `km/h`, `%`.
- Errors say what to do next ("Pick an ignition point on the map first").

## 8. Checklist for new UI

- [ ] Uses tokens (`var(--…)`), no new hex values without adding them here
- [ ] Fire, park and response colours keep their meaning
- [ ] Text contrast ≥ 4.5 : 1 (check with a contrast tool)
- [ ] Visible `:focus-visible` state
- [ ] Works at 800 px width
