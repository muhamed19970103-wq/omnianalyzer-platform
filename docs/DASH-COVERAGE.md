# Dashboards screen — coverage

> أسماء التصميم في شاشة الداشبورد بس. تغطية الماركات الـ28 (فين بتظهر
> وإيه اللي مش موصول) في `docs/chart-coverage.md`.

Measured against `src/omni/ui/assets/theme/screens/dashboards-light.qss`
(27 object names; the dark sheet carries the same set). "Wired" means the name
exists as an `objectName` or property in `src/omni`.

## 1. Design names that are wired

| Design name | Widget / class | Where |
| --- | --- | --- |
| `Sidebar` | `SideNav` (`QFrame`) | `ui/shell/b_shell.py` |
| `NavLink` | destination buttons | `SideNav` |
| `SidebarBadge` | count pills (6 / 4 / 37) | `SideNav` |
| `SidebarGroup` | "شجرة الحسابات" heading | `SideNav` |
| `BrandMark` | brand label | `SideNav` |
| `SidebarAvatar` | initials circle | `SideNav` |
| `Card` | every card frame, and the properties panel | `ui/views/dashboards.py` |
| `CardTitle` | card header label | `_card()` |
| `CardSub` | size badge in the header | `_card()` |
| `KpiCard`, `KpiLabel`, `KpiValue` | the four KPI cards | `ui/shell/b_shell.py` |
| `Breadcrumbs` | breadcrumb strip (other screens) | `ui/shell/breadcrumbs.py` |
| `Ribbon` | ribbon (other screens) | `ui/shell/ribbon.py` |
| `Current` | current-step label state | `StepBar` |

## 2. Design names with no widget yet, and why

| Design name | Why it is not connected |
| --- | --- |
| `TitleBar`, `AppTitle`, `WinBtn` | the window keeps the ordinary system title bar by decision, so there is no drawn title strip and no window buttons |
| `Canvas`, `Surface` | containers of the mock's own layout; this build's scroll areas carry no such object name yet |
| `BalanceTable` | that table belongs to the analysis screen, not to the dashboards screen |
| `AlertTitle`, `AlertTime`, `AlertRow` | the alerts are a `QTableWidget` with cells, not the mock's per-row widget; mapping them means rebuilding the list as row widgets |
| `KpiMeta` | `KpiCard` draws its own meta line; the design's separate meta label has no counterpart |
| `RibbonTitle`, `SidebarIconMuted` | the ribbon is hidden on this screen (focus mode), and the sidebar icons use `NavIcon` instead of the muted variant |

Object names this build uses that the design sheet does not carry, styled from
the tokens in `b_theme.shell_qss`: `ProjectBar`, `TabsBar`, `ChipsBar`,
`StatusBar`, `stepBarRow`, `AccountTree`, `SearchBox`.

## 3. Commands with no home in the mock, and where they went

| Command (old shell) | New home |
| --- | --- |
| theme toggle, search, filter, import, export, dashboard, pipeline, review queue | the `⋯` menu in the project bar (emits the same ribbon keys) |
| import / refresh / last row / copy cell / search / filter / pin / clear filters / top / bottom / export Excel / dashboard / design / pipeline / review queue | the ribbon on every other screen; hidden here so the dashboards screen owns its four bars |
| save design / save a copy | the properties panel buttons |
| tour (F1), command palette (Ctrl+K), source of number (Ctrl+Shift+P) | keyboard shortcuts, still active on this screen |
