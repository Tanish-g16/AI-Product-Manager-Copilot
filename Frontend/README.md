# NEXORA Product Intelligence

NEXORA is a responsive product intelligence workspace for turning customer feedback into themes, prioritized opportunities, product documents, roadmap recommendations, and strategy reports. The React/Vite frontend includes keyboard-accessible navigation, reduced-motion support, search and evidence filters, empty and error states, and a consistent light workspace UI with a dark, branded sign-in experience.

## Run locally

```bash
npm install
npm run dev
```

Configure `VITE_API_BASE_URL` to point to the FastAPI backend. For local development:

```text
VITE_API_BASE_URL=http://localhost:8000
```

The typed API boundary in [`src/api.ts`](./src/api.ts) connects authentication, workspaces, feedback, analysis, Copilot, scoring, PRDs and user stories, roadmaps, reports, and administrator workflows. API failures are surfaced in the relevant screens rather than replaced with success-shaped sample data. Google and Microsoft OAuth buttons are visual affordances only and require provider/backend integration.

The workspace language selector offers English and all 22 scheduled Indian languages. Navigation and core Copilot actions use a locale catalog; many page-specific labels and workflows are still English. Copilot passes the selected language to the configured AI model and leaves original evidence unchanged. Model language quality is provider-dependent and has not been validated across all languages.

## Checks

```bash
npm run lint
npm run build
npm run preview
```

The frontend is not, by itself, a production deployment: configure and verify the backend URL, TLS, authentication and MFA delivery, server-enforced permissions, and any required AI/Jira integrations in the target environment. Never put provider credentials in frontend environment variables.

For page behavior, responsive design, accessibility, API boundaries, and deployment notes, see [`docs/NEXORA-UI-DOCUMENTATION.md`](./docs/NEXORA-UI-DOCUMENTATION.md).
