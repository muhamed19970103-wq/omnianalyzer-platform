# CHANGELOG

## Design colours measured from the mock

Every value below was read from the dashboard mock's own pixels (light:
`OmniAnalyzer-UI-dashboards-911a84cd.png`, dark: `-4fe9c35b.png`) and written
into `src/omni/ui/assets/theme/tokens.json` and `tokens.final.json`. The
generated sheets in `assets/theme/screens/` were rebuilt from the tokens with
the designer's generator, so no sheet carries a hand-typed colour.

| Token | Before | After | Where it came from |
| --- | --- | --- | --- |
| `color.light.bg_sidebar` | `#0F2C49` | `#0C243E` | mock pixels, sidebar in light mode |
| `color.dark.bg_sidebar` | `#0F2C49` (no separate dark key) | `#0B2136` | mock pixels, sidebar in dark mode |
| `color.light.bg_topbar` | absent | `#07192B` | mock pixels, top strip in light mode |
| `color.dark.bg_topbar` | absent | `#07192B` | mock pixels, top strip in dark mode |

`tests/test_theme_tokens_applied.py` fails if a sheet and its token disagree.
