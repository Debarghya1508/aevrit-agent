# AEVRIT OBSIDIAN — Design System

## 1. Philosophy
AEVRIT OBSIDIAN is an architectural, desktop-first design system built for a locally running Personal Intelligence Operating System. It prioritizes:
- **80% Obsidian & Graphite**: Deep low-luminance surfaces (`#050609` to `#151D27`) separated by `1px` structural hairlines (`rgba(240, 244, 248, 0.07)`–`0.22`).
- **15% Silver & Steel Typography**: High-contrast primary copy (`#F0F4F8`), calm secondary copy (`#A0AAB8`), and restrained metadata (`#647182`).
- **5% Semantic Accent**: Cool cyan (`#71DFFF`, `#00BFFF`) for primary actions, active navigation bars, and Intelligence Core telemetry; `#54D6A0` (success), `#F2BC68` (warning / awaiting approval), `#FF646E` (critical / error).

## 2. Color Tokens (`frontend/src/index.css`)
| Token | Value | Usage |
|---|---|---|
| `--obs-canvas` | `#050609` | Primary application canvas |
| `--obs-canvas-2` | `#080B10` | Secondary surface & panels |
| `--obs-nav` | `#090D13` | Left navigation rail & modals |
| `--obs-elevated` | `#10151D` | Elevated surfaces & active nav rows |
| `--obs-interactive` | `#151D27` | Interactive hover & highlight states |
| `--obs-text` | `#F0F4F8` | Primary text |
| `--obs-text-secondary` | `#A0AAB8` | Secondary copy & labels |
| `--obs-text-muted` | `#647182` | Technical metadata & timestamps |
| `--obs-cyan` | `#71DFFF` | Intelligence accent & primary CTA |
| `--obs-cyan-active` | `#00BFFF` | Active rail indicator & focus rings |
| `--obs-cool` | `#9CB8FF` | Tool execution state |
| `--obs-ok` | `#54D6A0` | Verified / connected / success |
| `--obs-warn` | `#F2BC68` | Pending approval / disconnected warning |
| `--obs-critical` | `#FF646E` | Error / destructive action |

## 3. Self-Hosted Typography
Bundled locally via `@fontsource` (zero external font CDN dependency):
- **Display**: `Space Grotesk` (`400`, `500`, `600`) for workspace titles (`font-display`).
- **Interface**: `Inter` (`400`, `500`, `600`) for body copy, lists, and forms.
- **Technical**: `JetBrains Mono` (`400`, `500`) for timestamps, schedules, hashes, IDs, and `tabular-nums`.

## 4. AEVRIT Intelligence Core (`src/components/IntelligenceCore.tsx`)
Lightweight HTML5 2D Canvas instrument featuring a polyhedral faceted nucleus, segmented counter-rotating orbital rings, and 60 calibration ticks.
- **7 Real Backend-Driven States**: `standby`, `processing`, `tool_execution`, `awaiting_approval`, `completed`, `error`, `offline`.
- **Performance & Accessibility**: Caps `devicePixelRatio <= 2`, pauses `requestAnimationFrame` when `document.hidden` is true, and switches to static rendering under `prefers-reduced-motion` or Low-Power Core mode.

## 5. Motion & Accessibility
- Immediate feedback: `80–120ms`; standard transitions: `150–220ms` (`cubic-bezier(0.22, 1, 0.36, 1)`).
- Full `@media (prefers-reduced-motion: reduce)` override.
- Global `:focus-visible` ring (`1.5px solid #00BFFF`), Escape-closable dialogs and drawers, and accessible `aria-label`s on icon-only controls.
