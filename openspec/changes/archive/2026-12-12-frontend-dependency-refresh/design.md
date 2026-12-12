# Design

## Context

The frontend is a Vite 8, React, TypeScript, and Tailwind 3 application. CI runs on Node 20. Current production behavior includes a provider popover, streamed OCR review, and Markdown/KaTeX preview.

## Goals / Non-Goals

**Goals:** Resolve the known lockfile advisories, keep dependency peers compatible, and preserve the existing user flows while satisfying the updated Hooks lint rules.

**Non-Goals:** Migrate Tailwind 3 to 4, redesign the interface, or change the OCR/export contract.

## Decisions

- Align React, React DOM, and both React type packages in the same major line.
- Upgrade ESLint, `@eslint/js`, and `eslint-plugin-react-hooks` as one compatible set.
- Keep KaTeX on 0.18.4 because 0.19 requires Node 22 while the CI workflows use Node 20.
- Resolve installed packages to the newest versions allowed by the manifest ranges, then install from the lockfile with `npm ci`.
- Fix hook patterns rather than weakening rules.

## Risks / Trade-offs

- React, Vite, Vitest, and ESLint cross major versions. CI and a real browser run must exercise provider selection, import, streaming review, and export startup.
- Vite may produce a chunk-size advisory. Report measured bundle output separately; do not hide the warning with an arbitrary limit.