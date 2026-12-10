# NEXORA Product Intelligence

## UI and product documentation

NEXORA Product Intelligence is a clear, enterprise-focused product intelligence workspace. It helps product teams turn customer feedback into themes, opportunities, prioritization decisions, product documents, and roadmap planning.

The frontend is built with React, TypeScript, Vite, Lucide icons, Recharts, and responsive CSS. Workspace, feedback, authentication, and AI actions use the typed API boundary in `src/api.ts`; screens show empty and error states when data or services are unavailable rather than treating sample content as live results. The authenticated workspace has grouped navigation, a persistent light/dark theme preference, and a mobile quick-navigation bar.

The workspace language picker lists English and the 22 scheduled Indian languages. The current locale catalog translates the main navigation and selected shell/Copilot actions; it is an initial localization foundation, not a complete translation of every screen. Copilot passes the locale to the AI service as a response-language instruction while preserving original feedback and citations. Validate each model/language pair with native speakers before presenting its output as production-quality.

---

## 1. Product direction

### Product name

**NEXORA Product Intelligence**

### Product promise

> Turn customer voice into momentum.

### Primary users

- Product managers
- Product leaders
- Customer success teams
- Product operations teams
- Research and insights teams
- Founders and cross-functional product teams

### Core user journey

1. Sign in or create a workspace.
2. Complete two-step verification.
3. Import customer feedback.
4. Review imported records and validation results.
5. Explore sentiment, themes, pain points, and evidence.
6. Convert recurring requests into feature opportunities.
7. Prioritize opportunities using transparent scoring.
8. Create PRDs and user stories.
9. Ask Product Copilot grounded questions.
10. Move opportunities into the roadmap.
11. Review product reports and workspace settings.

---

## 2. Completed pages

### Authentication pages

#### Sign in

Purpose: give returning users a focused, secure entry point.

Included:

- Work email field
- Password field
- Role-aware entry routes: `/login` for personal users, `/login/pm` for Product Managers, and `/login/admin` for administrators
- Password visibility toggle
- Keep-me-signed-in checkbox
- Forgot password action
- Google and Microsoft sign-in affordances (OAuth is not wired)
- Link to registration
- Dark navy branded layout
- Product positioning and trust message

#### Registration

Purpose: allow a new user to begin creating a NEXORA workspace.

Included:

- Full name field
- Work email field
- Create workspace action
- Link back to sign in
- Same visual system as the sign-in experience

#### Two-step verification

Purpose: provide the frontend experience for multi-factor verification.

Included:

- Six individual verification inputs
- Numeric-only input handling
- Verification error when fewer than six digits are entered
- Resend code affordance
- Secure-access messaging
- Continue into the workspace after verification

> The UI calls the login verification and resend endpoints. Email delivery, rate limits, secure production session handling, and deployment configuration must be verified in the target environment.

#### Forgot password

Purpose: begin a password recovery flow.

Included:

- Work email field
- Reset link action
- Return-to-sign-in action

#### Reset password

Purpose: allow a user to set a new password after recovery.

Included:

- New password field
- Password visibility toggle
- Minimum password length validation
- Update password action
- Return-to-sign-in action

---

### Workspace pages

#### Overview

Purpose: provide a high-level view of product intelligence activity.

Included:

- Personalized greeting
- Workspace summary
- Import feedback primary action
- Feedback volume chart
- Sentiment distribution donut chart
- Total feedback metric
- Positive sentiment metric
- Negative sentiment metric
- Classified coverage metric
- Top customer themes
- Next best actions
- Decisions awaiting outcome, based on completed roadmap items with an unmeasured outcome
- Recent activity
- Links into Insights, Feedback, Feature Requests, Prioritization, and Product Copilot

The roadmap outcome widget distinguishes loading and API failure states, offers retry on failure, and links to the roadmap for measurement updates. It does not infer a trust score or count unmeasured items as failed decisions.

#### Customer Feedback

Purpose: let teams search, filter, inspect, and understand customer feedback.

Included:

- Feedback text search and reset
- Shared product, source, sentiment, customer segment, and date filters
- Filtered counts and evidence are recalculated together; the displayed denominator reflects the matching analysis
- Sentiment badges
- Theme tags
- Source and date columns
- Responsive feedback table
- Export the currently filtered feedback records to CSV
- Feedback detail panel
- Original customer text distinction
- AI interpretation notice
- Evidence metadata
- Explicit loading failures for records and AI explanations

#### Feedback import

Purpose: guide users through importing a CSV file safely.

Included:

1. Select a CSV or JSON file
2. Review a sample and validation summary
3. Confirm the import
4. Review the import result

The flow includes:

- CSV file guidance
- Backend validation results
- Accepted/rejected/duplicate review messaging
- Confirmation action

#### Customer Insights

Purpose: help teams understand why customers are happy, frustrated, or requesting change.

Included:

- Shared product, source, sentiment, customer segment, and date filters
- Search across analyzed themes
- Filter by evidence relative to the workspace median
- Sort by strongest evidence or name
- Theme cards with record counts and share of feedback
- Click negative-aspect rows or finding evidence counts to inspect all linked feedback in a dismissible dialog
- Evidence dialogs show original feedback, sentiment, theme, source, and date; close with the X button, Escape, or an outside click
- Empty and no-match states with clear recovery actions
- Copilot workspace intelligence separates all-record theme/product rollups from the smaller evidence set cited by agents

#### Feature Requests

Purpose: turn recurring customer requests into product opportunities.

Included:

- Shared product, source, sentiment, customer segment, and date filters
- Search and filter recurring analyzed themes as candidate opportunities
- Sort by evidence strength or name
- Supporting record count and share of feedback
- Navigation into backend-scored prioritization
- Open all linked feedback from a theme title or its evidence count
- Export themes, feedback counts, shares, and evidence IDs to CSV

#### Prioritize Opportunities

Purpose: make product prioritization transparent.

Included:

- Shared product, source, sentiment, customer segment, and date filters
- RICE model explanation
- Reach
- Impact
- Confidence
- Effort
- Calculated score
- Priority category
- Supporting evidence count
- Backend-calculated scores using RICE or weighted impact
- Visible score assumptions and warnings
- Required source notes for reach, impact, confidence, and effort; scores are marked provisional and scoped to the current filters
- Inspect supporting feedback for each score and export scored opportunities to CSV

Current formula displayed:

```text
RICE score = Reach × Impact × Confidence ÷ Effort
```

The final scoring definitions and units should be confirmed with the backend or analytics owner before production.

#### Product Documents

Purpose: create and maintain product requirements and user stories.

Included:

- PRD generation from workspace feedback
- User story generation from a PRD
- Problem statement
- Goals
- Proposed solution
- Requirements and acceptance criteria
- Success metrics
- Risks and open questions
- Optional Jira issue creation for a story

#### Product Copilot

Purpose: answer product questions using the configured workspace Copilot service.

Included:

- Shared product, source, sentiment, customer segment, and date filters for questions and workspace-agent runs
- Workspace-grounded question input
- Clear general-guidance state when no feedback is available
- Multi-agent request routed to the backend `/multi-agent/query` endpoint
- Synthesized answer, sentiment chart, recommendations, and scored RICE opportunities
- Separate evidence, strategy, prioritization, and delivery agent outputs
- Agent provider/model status, explicit completion/failure state, and retrieved feedback citations
- Question analysis runs only the requested agents; the saved workspace-wide snapshot refreshes after feedback imports
- Explicit service errors

Copilot output should be reviewed against its supporting evidence before making product decisions.
Model-generated drafts require a configured provider. Deterministic output is only used when the backend fallback option is
explicitly enabled; unavailable provider output is shown as an error rather than labelled as model-generated.

The Insights page uses the analysis response's observed/inferred findings, confidence,
sentiment mix, aspect-level negative share, and run metadata. Generated executive
reports are loaded from and saved to workspace artifacts.

#### Product Roadmap

Purpose: organize opportunities into planning horizons.

Included:

- Shared product, source, sentiment, customer segment, and date filters
- Now column
- Next column
- Later column
- Backend-recommended milestones
- Supporting evidence and score
- Editable owner, status, target date, success metric, baseline metric, actual result, outcome status, and Jira link, saved with optimistic artifact versioning
- A responsive Now → Next → Later sequence summary, with evidence popups on roadmap items
- Export the selected plan, milestones, scores, dependencies, evidence IDs, and outcome metrics to CSV
- Responsive roadmap cards

#### Admin quality scorecard

Administrators can upload a reviewed-label CSV using these headers:

```text
feedback_id,expected_sentiment,expected_theme,expected_aspects
```

`expected_sentiment` must be `positive`, `neutral`, or `negative`; optional `expected_aspects` values are separated by semicolons or vertical bars. Metrics include sentiment accuracy and macro F1, exact normalized theme-label agreement, aspect F1, and evidence-ID existence. Evaluation labels are sent with one request and are not persisted. Evidence-ID integrity does not claim that a citation semantically supports a generated statement.

#### Reports and Product Performance

Purpose: communicate customer signals and strategic recommendations.

Included:

- Backend-generated executive summary
- Customer signal and strategic priorities
- Next steps and risks
- CSV export and browser print/save as PDF
- Saved report history with a notice when a report reflects an earlier analysis

#### Settings

Purpose: manage workspace configuration.

Included:

- Workspace profile
- Members and permissions section
- Data sources section
- Account preferences section
- Privacy and data section
- Workspace name editing
- Workspace description editing
- Workspace profile editing and save action
- Data-source limits and account role details
- Privacy and data boundary information
- Explicit, typed-confirmation deletion of feedback, import previews, analysis/agent/scoring runs, jobs, and generated artifacts; workspace access remains
- Deletion is restricted to workspace owners/admins, audited, and never run automatically
- Explicit backend status feedback

---

## 3. Shared component system

### Application shell

- `App`
- Workspace connection, retry, and first-workspace setup gate
- Sidebar
- Workspace switcher for accounts with multiple workspaces
- Topbar
- Breadcrumbs
- Mobile navigation drawer
- Scrim overlay
- Profile control

### Navigation and actions

- Primary button
- Secondary button
- Text button
- Icon button
- Search trigger
- Notification center with unread count and live API/analysis error entries
- Filter button
- Select button
- Pagination button

### Data presentation

- Metric card
- Chart card
- Area chart
- Donut chart
- Theme row
- Data table
- Feature card
- Insight card
- Roadmap card
- Report summary
- Document list item

### Status and feedback

- Sentiment badge
- Priority badge
- Theme tag
- Confidence indicator
- Success state
- AI interpretation notice
- Empty state
- Inline error state
- Saved state
- Provisional planning state

### Overlays and workflows

- Import modal
- Feedback detail panel
- Authentication card
- Password controls
- Six-digit verification input
- Confirmation-style actions

---

## 4. Color system

### Core dark authentication palette

| Token | Color | Usage |
|---|---|---|
| Navy 950 | `#071326` | Authentication page background |
| Navy 900 | `#0B1930` | Auth card background |
| Navy 850 | `#0D1D37` | Preview panels and dark surfaces |
| Navy border | `#2B4772` | Auth borders |
| Navy grid | `#193153` | Decorative background grid |
| Blue primary | `#4F73EA` | Main auth action |
| Violet primary | `#7958DF` | Auth gradient endpoint |
| Blue glow | `#1A68D8` | Ambient glow |
| Violet glow | `#704CFF` | Ambient glow |
| Auth text | `#F4F7FF` | Main auth headings |
| Auth secondary | `#9BADC9` | Supporting auth text |

### Workspace light palette

| Token | Color | Usage |
|---|---|---|
| Background | `#F4F7FC` | Application background |
| Surface | `#FFFFFF` | Cards, tables, panels |
| Primary text | `#0F172A` | Main headings and values |
| Secondary text | `#64748B` | Supporting descriptions |
| Muted text | `#64748B` | Supporting descriptions and metadata |
| Primary action | `#4F46E5` | Main workspace actions |
| Primary hover | `#4338CA` | Hovered primary actions |
| Border | `#E2E8F2` | Card and table borders |
| Focus ring | `#82A2FF` | Keyboard focus |
| Sidebar | `#101B32` | Main navigation and workspace controls |
| Soft blue | `#EEF2FF` | Selected and focus-adjacent states |

### Semantic colors

| State | Foreground | Background |
|---|---|---|
| Positive | `#059669` | `#D1FAE5` |
| Negative | `#E11D48` | `#FFE4E6` |
| Neutral | `#64748B` | `#F1F5F9` |
| Warning | `#D97706` | `#FEF3C7` |
| Violet AI | `#7C3AED` | `#EDE9FE` |

Color is not the only signal. Statuses also use labels, icons, text, and layout.

---

The dark workspace theme uses a navy `#0B1220` canvas with high-contrast surfaces and the same semantic state colors. Violet is reserved for AI-related indicators; sentiment badges also use an icon and a text label.

## 5. Typography

- Font family: responsive system sans-serif stack, with role-specific heading families
- Base size: fluid `14px–16px`
- Admin accent: muted garnet with a technical display face
- Product Manager accent: teal with a humanist display face
- Personal workspace accent: blue with a neutral display face
- Primary body line-height: `1.5`
- Workspace page headings: responsive `27px–36px`
- Auth hero heading: responsive `38px–70px`
- Card headings: approximately `15px`
- Essential filter labels and table text: approximately `12px`
- Secondary metadata: approximately `10px–13px`
- Supporting descriptions use comfortable line height
- Font weights are used to establish hierarchy rather than relying on color alone

The interface avoids ultra-light text, compressed uppercase paragraphs, and small essential controls.
The role accent is also applied to primary actions and active navigation; status meaning remains available through text and icons.

---

## 6. Layout and responsive behavior

### Desktop

- Persistent sidebar
- Collapsible sidebar mode
- Sidebar navigation scrolls independently so Settings, account controls, and role pages remain reachable on short screens
- Multi-column dashboards that collapse as viewport space narrows
- Three-column roadmap
- Two-column document editor
- Data tables with controlled horizontal scrolling
- Navigation grouped into Understand, Decide, Execute, Workspace, and (for administrators) Admin sections

### Tablet

- Flexible metric grids
- Collapsible or condensed navigation
- Two-column content where space permits
- Responsive charts and cards

### Mobile

- Drawer navigation plus a fixed bottom quick-navigation bar
- Scrim overlay
- Single-column content
- Stacked page actions
- Mobile-friendly filter controls
- Horizontally scrollable table regions when required
- Roadmap columns become stacked sections
- Execution/outcome fields use a single-column form on narrow screens
- Document list becomes a horizontal selection row

The Copilot decision brief is shown before specialist and analytics detail. Workspace-wide analytics and saved workspace-agent detail are keyboard-operable disclosure sections to reduce initial information density.
- Authentication card becomes a single-column layout
- Theme and workspace filters remain accessible without horizontal overflow

Target viewport considerations:

- `320px`
- `375px`
- `480px`
- `768px`
- `850px`
- `1024px`
- `1440px`

---

## 7. Accessibility decisions

The UI includes:

- Semantic buttons and form controls
- Visible keyboard focus styles
- Accessible labels for icon-only controls
- `aria-current` on the active navigation item
- `aria-modal` and labelled dialogs
- Screen-reader labels for verification digits
- Strong readable contrast on primary text
- Status labels in addition to status colors
- Skip link to main content
- Search shortcut (`Ctrl+K` / `⌘K`)
- Reduced-motion support
- Keyboard-operable feedback detail actions
- Touch-friendly controls
- Responsive layouts that avoid fixed-width critical content
- Text alternatives for chart summaries
- Clear distinction between source feedback and AI interpretation

Before production, run:

- Keyboard-only navigation checks
- Screen-reader checks
- WCAG contrast testing
- Browser zoom testing to 200%
- Reduced-motion checks
- Mobile browser testing

---

## 8. Interaction and state behavior

### Loading

API-driven actions expose their in-progress state in the relevant control. The workspace gate distinguishes connection failures from accounts with no workspace and provides retry, sign-out, or workspace creation actions as appropriate.

### Empty

Empty states should explain what is missing and provide a next action, such as importing feedback or creating a feature request.

### Error

Errors should use plain language, preserve user input, and provide retry or recovery actions. Raw stack traces must never be shown. While authenticated, failed API requests and analysis-stream error events are added to the notification center immediately; opening the center marks current entries as read. Authentication-expiry responses are excluded to avoid duplicate notices during sign-out. This is in-app delivery while the workspace is open, not background push notifications when the app is closed.

### Success

Success states should confirm the actual action and returned values, such as accepted, rejected, and duplicate import counts.

### AI uncertainty

AI-generated interpretations are visually separated from original customer text. Review backend-provided evidence, assumptions, and limitations before making decisions.

### Search and idea filtering

The global page search opens with `Ctrl+K` or `⌘K`. Insights and Feature Requests can be searched by theme name and filtered above or below the median evidence count, then sorted by evidence or name.

---

## 9. Frontend/API boundary

The workspace stores the selected interface locale in `nexora_locale`. Copilot requests include `response_language`; the backend validates and forwards the locale to the AI service. Locale selection is not evidence that the configured model supports that language accurately. Non-English Copilot requests do not silently substitute English deterministic answers when evidence or a configured model is unavailable.

The typed API boundary is in `src/api.ts`. It currently calls the following endpoint groups:

```text
POST /api/auth/register
POST /api/auth/login
POST /api/auth/verify-login
POST /api/auth/resend-login
POST /api/auth/forgot-password
POST /api/auth/reset-password
GET  /api/auth/me
GET  /api/workspaces
POST /api/workspaces
PUT  /api/workspaces/{workspaceId}
POST /api/workspaces/{workspaceId}/feedback/import
POST /api/workspaces/{workspaceId}/feedback/validate
POST /api/workspaces/{workspaceId}/feedback/import/confirm
GET  /api/workspaces/{workspaceId}/overview
GET  /api/workspaces/{workspaceId}/feedback
POST /api/workspaces/{workspaceId}/opportunities/score
GET  /api/workspaces/{workspaceId}/prioritization-runs
GET  /api/workspaces/{workspaceId}/analysis-runs
GET  /api/workspaces/{workspaceId}/artifacts
POST /api/workspaces/{workspaceId}/copilot/query
POST /api/workspaces/{workspaceId}/multi-agent/query
POST /api/workspaces/{workspaceId}/multi-agent/query/stream
POST /api/workspaces/{workspaceId}/explain
POST /api/workspaces/{workspaceId}/artifacts/prd
POST /api/workspaces/{workspaceId}/artifacts/user-stories
POST /api/workspaces/{workspaceId}/roadmap/plan
POST /api/workspaces/{workspaceId}/reports/strategy
```

The frontend must not:

- Store provider API keys
- Store database credentials
- Call AI providers directly
- Present unavailable API results as successful
- Claim permissions the backend does not enforce

The streaming Copilot endpoint relays server-sent events from the AI service: role start, each role result, synthesis start, and the final response. Per-agent durations are measured by the service; failed roles are identified separately and do not suppress other completed roles. Reports can be exported as CSV or printed/saved to PDF by the browser.

Workspace sentiment counts are derived from persisted per-feedback predictions, not generated agent prose. Percentages use only classified records and are rounded to tenths with a largest-remainder allocation so the displayed classes total 100%. Mixed wording is assigned according to the configured classifier's net-polarity rule; the dashboard does not invent a separate mixed count.

The analysis response includes dated sentiment buckets at daily, weekly, and monthly resolutions. The strategy report uses these persisted analysis values, the matching saved agent run (same analysis ID), cited feedback, and exact counts used in the dashboard. A saved report remains a snapshot; the UI identifies it when a newer workspace analysis exists. PDF output is browser print-to-PDF; CSV includes the report summary and findings and uses spreadsheet-safe escaped cells.

---

## 10. Authentication and deployment requirements

The frontend calls backend authentication endpoints for registration, sign-in, email-code verification/resend, password recovery, and account details. Production deployment still needs:

- Product Manager registration is an approval-gated request; the confirmation dialog shows whether administrator email delivery succeeded.
- The Admin dashboard refreshes account requests plus MongoDB and AI-service health every 30 seconds, supports approval/decline, and can permanently remove Product Manager accounts.
- Product Manager dashboards use saved workspace analysis runs, feedback sentiment, and themes. These are backend results, not fabricated sample activity.
- Overview analysis can be refreshed from both the user and Product Manager dashboards. Imports refresh the shared workspace analysis, and saved PRDs, user stories, roadmaps, and reports are reloaded from workspace artifacts.
- AI token consumption and per-agent accuracy are not currently collected by the backend and are intentionally not presented as live metrics.
- Secure token/session storage and expiry behavior
- Verified SMTP delivery to active administrators and applicants, MFA enforcement, account lockout, and rate limiting
- OAuth callback handling for Google and Microsoft
- Server-enforced workspace permissions
- Audit logging for security events
- Verification that the configured AI and Jira integrations are available and correctly scoped

---

## 11. Deployment readiness

### Local development

```bash
npm install
npm run dev
```

### Production build

```bash
npm run lint
npm run build
npm run preview
```

### Environment variable

```text
VITE_API_BASE_URL=http://localhost:8000
```

Use `.env.example` as the starting point for local configuration. Never commit secrets.

### Current build note

The production build succeeds. Vite reports a non-blocking bundle-size warning because Recharts is included in the main client bundle. Code splitting can be added later if initial load performance becomes a priority.

---

## 12. Source structure

```text
src/
  App.tsx       Main shell, pages, auth screens, and shared UI composition
  api.ts        Typed API request boundary
  index.css     Existing component and workflow styles
  refresh.css   Responsive product-wide visual system and accessibility states
  main.tsx      React entry point
docs/
  NEXORA-UI-DOCUMENTATION.md
README.md
.env.example
index.html
package.json
```

---

## 13. Definition of frontend completion

The frontend milestone is ready for integration testing when:

- All core pages are reachable through the application shell.
- Authentication screens call the configured backend endpoints.
- Dark navy branded auth visuals are present.
- Workspace pages share one coherent design language.
- Desktop, tablet, and mobile layouts are usable.
- Key controls have focus states and accessible labels.
- Source evidence and AI interpretations are visually distinct.
- Empty and error states are documented and visible.
- No secrets are committed.
- Lint and production build pass.

Production readiness depends on environment-specific backend, security, and integration checks; a successful frontend build alone does not certify deployment readiness.
