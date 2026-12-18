# AEVRIT Studio — UI Architecture

## 1. Application Shell & State (`src/App.tsx`, `src/lib/uiStore.tsx`, `src/components/Layout.tsx`)
- **UIProvider (`uiStore.tsx`)**: Persists `sidebarCollapsed`, `density` (`comfortable` | `compact`), `focusMode`, and `lowPowerCore` in `localStorage`, and exposes `coreState` / `setCoreStatus` for the Intelligence Core plus `paletteOpen` (`Ctrl+K` / `Cmd+K`).
- **Collapsible Navigation Rail (`Layout.tsx`)**: Supports expanded (`216px`) and icon-only (`56px`) desktop modes, plus a responsive slide-over drawer below `1024px`. Grouped into **Command**, **Intelligence**, **Communications**, **Productivity**, **Operations**, and **System**.
- **Top Utility Bar**: Workspace breadcrumb with `IntelligenceCoreEmblem`, `Ctrl+K` Global Command Search trigger, Low-Power Core toggle, Density toggle (`STD` / `CMP`), and Focus Mode toggle.
- **Bottom System Strip**: Displays live backend version (`/api/health`), Gmail status (`/api/gmail/auth/status`), active Flow schedule count (`/api/flow/jobs`), privacy lock (`PRIVACY: LOCAL · SENDS GATED`), and local time.

## 2. Global Command Palette (`src/components/CommandPalette.tsx`)
- Triggered via `Ctrl+K` / `Cmd+K` or the top utility bar.
- Searches workspaces, quick actions, installed skills (`/api/skills`), ranked career opportunities (`/api/career/opportunities`), and Flow jobs (`/api/flow/jobs`), with recent-command history, match highlighting, and `↑`/`↓`/`Enter`/`Esc` keyboard navigation.

## 3. Workspace Composition
- **Command Centre (`Overview.tsx`)**: Spatial Intelligence Core + natural-language command bar + contextual quick actions + hairline-divided operational attention (`Approvals`, `Inbox Briefing`, `Deadlines`) + right-hand contextual rail (`Ranked Opportunities`, `Recent Conversations`, `Automation` runs).
- **Agent Workspace (`AgentChat.tsx`)**: 3-region layout with searchable session navigator, editorial dialogue with fenced code block copy controls, docked composer, and collapsible **Context Inspector** showing real session metadata, approved memory references, and active skills.
- **Smart Inbox (`SmartInbox.tsx`)**: Searchable, paginated Gmail reader with category filters, thread view, deadline scanner, and Local SQLite vs. Gmail Drafts distinction.
- **Career Intelligence (`Career.tsx`) & Pipeline (`CareerKanban.tsx`)**: Eligibility-gated discovery, transparent ranking weights, verified-facts document tailoring/versioning, and 12-stage Kanban board.
- **Memory (`Memory.tsx`)**: Searchable memory registry, verified profile facts, resume import, and an interactive **Knowledge Graph** derived strictly from real stored facts and memory entries.
- **Skills (`SkillsLibrary.tsx`)**: `SKILL.md` registry, version history/rollback, governed skill candidates, and clear separation between predefined handler execution and Hermes CLI execution.
- **Automation (`Flow.tsx`)**: APScheduler jobs table and a **Chronological Execution Timeline** backed by `/api/flow/runs`.
- **Calendar, Connect, Approvals, Mail, Settings**: Purpose-built workspaces preserving all OAuth, companion-mode, and approval-gating boundaries.
