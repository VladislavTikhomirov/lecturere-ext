# Lecturer.AI — Design System & UX Spec (v1)

> Agent-executable spec. Each task in §9 is independently shippable and has acceptance criteria.
> Target register: **calm academic warmth**. Primary accent: **slate blue**.
> Design thesis: spend boldness in exactly one place — the **graph view** is the signature.
> Everything else stays quiet and disciplined so the graph reads as the memorable moment.

---

## 1. Goals and non-goals

**Goals**
- Friendly to first-time users: a newcomer reaches a correct, cited answer with minimal effort and never hits a dead empty screen.
- Easily navigable: one consistent shell and one spatial model across every page.
- Visually coherent: one token-driven stylesheet, light and dark, applied to *every* surface including auth.

**Non-goals (v1)**
- No new backend features. This is a frontend/UX layer over the existing `server.js` + per-subject Graph RAG.
- No mobile-native build. Responsive down to a narrow viewport is required; a dedicated mobile app is out of scope.

---

## 2. Information architecture

Two zones, one shell.

**Signed out:** `index.html` (landing) → `login.html` / `register.html` → `forgot-password.html`. Job: explain the value, get the user in fast.

**Signed in — one shared shell.** Persistent chrome: top bar + left subject rail. The **active subject is shell state**, not per-view: it is selected once in the left rail and persists across views. Switching subjects re-renders whatever view is open; it never bounces the user back to a picker.

Top-level destinations in the shell:
- **Chat** (`subjects.html`) — the conversation workspace for the active subject. Default home.
- **Graph** (`graph.html`) — an independent view that displays the per-subject RAG graph built from that subject's documents. Not a sub-mode of chat; a peer you can wander into and back out of.
- **Account** (`account.html`) — settings, including the Local/Cloud mode preference.
- **Admin** (`admin.html`) — role-gated; never shown to non-admins, and never a navigational dead end (always a clear way back to Chat).

The mental model to reinforce in copy and layout: **a subject is a shelf, its documents are the books on it, and the assistant is a tutor that has read only that shelf.** Per-subject graph isolation is therefore honest, not a limitation — the UI should make it legible without explanation.

---

## 3. Design tokens — `tokens.css`

This file is Tier 0. It replaces `style.css`, `modern.css`, and `subjects_modern.css` as the single source of truth. Every other stylesheet consumes these variables and defines **no raw hex**.

```css
:root {
  /* Surfaces (warm paper — the load-bearing "warm" choice) */
  --paper:        #F7F3EC;  /* page background */
  --card:         #FCFAF5;  /* raised cards, message bubbles */
  --panel:        #EFE9DE;  /* rails, side panels */
  --border:       #E2DACB;  /* default hairline */
  --border-strong:#D4C9B5;  /* hover / emphasis dividers */

  /* Ink — warm near-black, never #000 */
  --ink:          #232019;  /* primary text */
  --text-2:       #6A6456;  /* secondary */
  --text-muted:   #9C9485;  /* placeholders, captions */

  /* Accent — slate blue, the one navigation/link colour */
  --accent:       #3F6BA3;
  --accent-hover: #345A88;
  --accent-tint:  #E7EEF6;  /* accent backgrounds, selected rail item */
  --on-accent:    #FFFFFF;

  /* Semantic states — wired to the ingestion funnel */
  --success:      #3C6D4E;  --success-tint: #E7F0E8;  /* document ingested */
  --warning:      #9A6E1C;  --warning-tint: #F6ECD8;
  --danger:       #A03A33;  --danger-tint:  #F5E3E1;  /* upload/ingest failed */

  /* Shape and rhythm */
  --radius-sm:   6px;
  --radius:      10px;
  --radius-card: 14px;
  --space-1: 4px; --space-2: 8px; --space-3: 12px;
  --space-4: 16px; --space-6: 24px; --space-8: 32px;

  /* Type (see §3.1 — swappable) */
  --font-ui:      "IBM Plex Sans", system-ui, sans-serif;
  --font-display: "IBM Plex Serif", Georgia, serif;
  --font-mono:    "IBM Plex Mono", ui-monospace, monospace;
}

@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --paper:        #1A1813;
    --card:         #232019;
    --panel:        #2B271F;
    --border:       #3A3428;
    --border-strong:#4A4334;

    --ink:          #ECE6D9;
    --text-2:       #ADA593;
    --text-muted:   #7C7566;

    --accent:       #7FA9D6;
    --accent-hover: #92B6DD;
    --accent-tint:  #21303F;
    --on-accent:    #11243A;  /* accent is light in dark mode → dark text on it */

    --success: #80B594;  --success-tint: #1E2E24;
    --warning: #D3A24F;  --warning-tint: #2E2716;
    --danger:  #D6877F;  --danger-tint:  #2E1C1A;
  }
}
```

Add an explicit `[data-theme="dark"]` override block mirroring the media query so the Account page can offer a manual light/dark/system toggle.

### 3.1 Typography

Recommended pairing — coherent, slightly technical-academic, and deliberately *not* the high-contrast literary serif that reads as AI-default: the **IBM Plex superfamily**. Sans for all UI and body, Serif used sparingly for the landing hero and page titles only, Mono for citations, graph labels, and code. This is a swappable choice — because it's tokenised, changing all three faces is a three-line edit. If you have a face you prefer, tell me and I'll reset the tokens.

Type scale (UI): 12 / 13 / 14 / 16 / 18 / 22 / 28. Two weights only in UI: 400 and 500. Reserve heavier weights for the serif display face.

### 3.2 Graph categorical scale — separate from the brand palette

The graph view colours Leiden communities and must NOT draw from the one-accent brand system. This is a purpose-built 10-colour scale, muted to sit calmly on warm paper and distinguishable in both modes. Pair colour with a second cue (node shape or border weight) so communities never rely on hue alone.

```css
:root {
  --g1:#4E7CA8; --g2:#6E9A6B; --g3:#C08457; --g4:#8A5A78; --g5:#4F938C;
  --g6:#C0A24E; --g7:#C07A7A; --g8:#6B6CA8; --g9:#8A9255; --g10:#A8624C;
}
```

In dark mode, raise each by ~12% luminance (a generated `--gN` dark block, or apply a `filter: brightness(1.12)` on the graph layer). Edges and the canvas use `--border` / `--paper` so the graph feels native to the shell.

---

## 4. App shell and navigation

- **Top bar (all signed-in pages):** wordmark left; right side carries the mode indicator (`Local · gemma3:12b` / `Cloud · sonnet`) as a quiet chip, plus account menu. The mode chip is honest signalling of what's answering and what it costs — read-only here, set in Account.
- **Left subject rail (persistent):** subject list with the active subject in `--accent-tint`; a `+ New subject` affordance pinned at the bottom. Collapsible.
- **View switch:** Chat / Graph presented as peer destinations (top bar or rail), both reading the active subject.
- **Account / Admin:** reachable from the account menu. Admin entry only renders for admin role and always offers a route back to Chat.
- **Responsive:** below ~720px the left rail collapses behind a menu button and side panels become overlay sheets. The chat composer and message stream are the only always-visible elements on a narrow screen.

---

## 5. The new-user funnel — acceptance criteria

This is the friendliness backbone. Treat each as a pass/fail gate.

1. **Pre-seeded demo subject.** A new account opens with `Demo: Intro to Machine Learning`, documents already ingested. The user can get a cited answer in zero setup clicks. Deleting it reveals the standard empty states. *(Decision pending: seed per-account on first login vs a shared read-only demo — see §10.)*
2. **No dead empty screen.** Every empty state is an invitation that teaches, not an apology (see §7). Subjects-empty, chat-empty, and materials-empty each have copy + a single clear action.
3. **Ingestion is never silent.** From upload to ready, the materials panel shows a progress chip that narrates state (`Reading…` → `Chunking…` → `Building the graph…` → `Ready`). A 10–60s silent freeze is a fail. On completion the chip settles into the document list with the success colour.
4. **Answers are cited.** Every assistant answer that used retrieval surfaces source chips below it (filename, hover = chunk preview, click = open document). This is the trust payload; an uncited retrieval answer is a fail.
5. **The blank chatbox is primed.** Chat-empty shows 2–3 example-question chips (derived from the subject's documents where possible). One click sends the question.

The trust arc the funnel must produce, in order: *it read my material* (ingestion narration) → *I can see what it built* (graph) → *here's exactly where this answer came from* (citations).

---

## 6. Component contracts

Each component lists behaviour, states, and microcopy. Microcopy is final unless flagged.

**Subject rail item** — default / hover / active (`--accent-tint` bg, `--accent` text). Active = the shell's current subject. Delete is behind a confirm modal (see below).

**Chat workspace** — three regions: subject rail (left, shared shell), conversation (center), materials (right, collapsible). Header echoes the active subject so scope is always visible. Message bubbles use `--card`.

**Materials panel + upload** — dropzone accepts PDF/DOCX/PPTX/TXT. Drag anywhere over the chat surface highlights a dashed drop target. Each document row shows state: `ingesting` (animated, with the narration chip), `ready` (success tick), `failed` (danger, with a Retry action). Empty: `Drop a PDF, DOCX, PPTX, or TXT to give this subject something to read.`

**Citations** — chips below assistant messages. Hover → chunk-text tooltip; click → open the document. Data already exists in the router's final chunks; stream a synthetic `SOURCES:[...]` line ahead of the answer and parse client-side.

**Graph view (the signature)** — full-canvas, per-subject. Communities coloured by the §3.2 scale; node = concept, edge = relation. Quiet chrome (paper canvas, hairline edges) so the graph itself is the focus. Empty: `This subject has no graph yet. Add documents and it'll build as they're read.` Spend the project's visual ambition here — considered layout, a calm load-in, hover-to-inspect a node.

**Auth pages** — brought onto `tokens.css`. Ruthlessly minimal: fewest fields, warm one-line copy, the shared wordmark. These are the literal first impression; default form styling here undoes the rest of the work.

**Account** — profile, Local/Cloud mode preference, and a light/dark/system theme toggle (drives `[data-theme]`).

**Confirm-before-delete modal** — used for subject and conversation deletes. Names the exact item; primary action carries the danger colour. One misclick must not destroy data.

**Streaming reasoning accordion (Tier 3)** — reasoning streams into a collapsible `Thoughts` element above each answer, open while streaming, auto-collapsing ~1s after the answer begins. Cloud already wraps reasoning in tags; Local already emits `STATUS:` lines — route those into the accordion instead of the message body.

---

## 7. Microcopy and voice

Voice: intelligent, warm, plain. Friendliness lives in the copy, not in extra chrome.

- Sentence case everywhere. No terminal punctuation on labels/buttons; helper and empty-state copy do end with a period.
- Verbs first on actions; the same word survives the whole flow (`Create subject` → toast `Subject created`).
- Empty states name the space, explain it in one line, end on a verb. Never "Nothing here yet."
- Errors say what happened and what to do, in the product's voice, no first person, no raw exception strings: `That upload failed partway through. Try again.`
- Cut filler: no "simply", "just", "easily", "successfully", "please".

Example empty states:
- Subjects: `Create your first subject — think of it like a folder for one course.` · action `New subject`
- Chat: `Ask anything about this subject's materials.` + example chips.
- Materials: as in §6.

---

## 8. What this is *not* doing (scope guard)

No change to retrieval, ingestion, or model routing logic. No new auth provider. The streaming reasoning accordion consumes signals that already exist. If a task seems to require backend changes beyond surfacing existing data (e.g. the `SOURCES:` line), stop and flag it rather than expanding scope.

---

## 9. Build sequence

Ordered by dependency and leverage. Ship top-down.

### Tier 0 — foundation (everything depends on this)
- **T0.1** Create `tokens.css` from §3. Wire it into every page `<head>` before any other stylesheet.
- **T0.2** Migrate `style.css`, `modern.css`, `subjects_modern.css` onto tokens; delete raw hex; collapse to one stylesheet (or one per page importing tokens). Acceptance: grep for `#` hex in CSS returns only `tokens.css`.
- **T0.3** Shared shell partial (top bar + left rail + mode chip) used by `subjects.html`, `graph.html`, `account.html`, `admin.html`. Acceptance: navigation chrome is identical across all four.

### Tier 1 — the new-user funnel
- **T1.1** Pre-seeded demo subject (resolve §10 decision first).
- **T1.2** Ingestion progress + narration in the materials panel. Acceptance: no silent state between upload and ready.
- **T1.3** Source citation chips (`SOURCES:` stream + client parse + hover/click).
- **T1.4** Teaching empty states for subjects / chat / materials, with example-question chips.
- **T1.5** Auth pages onto tokens; strip to minimal fields + warm copy.

### Tier 2 — navigability and safety
- **T2.1** Three-pane chat layout with collapsible side panels.
- **T2.2** Mode indicator in the shell (read-only), set in Account.
- **T2.3** Landing cleanup: hero → 6 features → CTA → footer. Remove the bento scroller; move docs/git-clone and "About Me" (with `vlad.jpeg`) to a footer link.
- **T2.4** Confirm-before-delete modals for subjects and conversations.
- **T2.5** Admin entry/return path; hide entirely for non-admins.

### Tier 3 — compounding polish
- **T3.1** Streaming reasoning accordion.
- **T3.2** Drag-and-drop upload with progress (reuse existing chip/spinner CSS).
- **T3.3** Real favicon, list skeletons on first paint, page transitions, keyboard-shortcut hints.

---

## 10. Decisions still pending

1. **Demo subject mechanism** — seed a private copy per account on first login (each user can edit/delete freely), or one shared read-only demo everyone sees? Per-account is friendlier; shared is cheaper to store. *Recommend per-account seed.*
2. **Typeface** — IBM Plex superfamily is the recommendation; confirm or substitute.
3. **Narrow-viewport behaviour** — confirm the rail-collapses-to-menu + panels-as-sheets approach, or specify a different mobile model.
4. **Existing graph community colours** — if `graph.html` already uses a set you want kept, the §3.2 scale should be rebuilt around it.
