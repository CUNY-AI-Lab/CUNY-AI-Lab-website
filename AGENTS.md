# AGENTS.md

## Recommended CAIL fleet practice

For the colleague-facing engineering and agent-review defaults, see the [CAIL Fleet Engineering and Review Practice](https://github.com/CUNY-AI-Lab/cail-knowledge-base/pull/27). This is recommended unless this repository's own contract or CI makes a rule mandatory. Use Luna workers for bounded independent tasks and Astra for an independent review of substantial or load-bearing changes; keep one primary owner responsible for the combined result and real-path verification.

These are the canonical instructions for working in this repository.

## Commands

Use the repository-pinned Bun 1.4.2; its lockfile supports the scoped overrides
required by the dependency audit gate.

```bash
bun install --frozen-lockfile
bun run dev      # Start dev server at localhost:4321
bun run build    # Build production site to ./dist/
bun run preview  # Preview production build locally
bun run lint     # Run Oxlint with the vendored anti-slop profile
bun run check    # Audit dependencies, lint, type-check, and build the site
```

## Lint

`bun run check` starts with the vendored full generic anti-slop profile in
`tools/oxlint/anti-slop/` (`bun run lint`). It covers `.ts`, `.mjs`, `.js`, and
the frontmatter and `<script>` blocks of `.astro` files. Fix findings at the
actual contract or boundary: parse `fetch` responses and form data with
`zod/mini` schemas as `request-access.astro` does (the mini build keeps the
client bundle small) rather than `typeof` checks, and keep DOM feature detection to the `in` operator. Do not add rule
suppressions, evasive wrappers, or generic `SAFETY` comments. Effect-specific
rules stay disabled because this repository has no Effect code.

## Architecture

Astro static site with Tailwind CSS. Production is served at `ailab.gc.cuny.edu`; see Deployment for which host currently serves it. `main` is governed by the `main-ci-required` repository ruleset: it requires the `Website CI` check on an up-to-date branch, and blocks force pushes and branch deletion. The only bypass actor is `smorello87`, who may commit and push straight to `main`. Everyone else — including the other repo admins — must open a pull request and let `Website CI` pass; no formal approval is required, but ask one independent reviewer to look at substantive changes.

Because a bypassed push skips CI, run `bun run build` locally before pushing to `main`, and confirm the deployment afterward (see Deployment) rather than relying on a green check.

## Deployment

- This repo no longer deploys to Cloudflare. The `cail-website` Worker (`https://cail-website.ailab-452.workers.dev`) now serves the dev site from the separate private repo `cail-website-dev`. Do not run `bun run deploy:cloudflare` without `--dry-run` from here: the Worker name in `wrangler.jsonc` is still `cail-website`, so a real deploy would replace the dev site. `wrangler.jsonc` stays for local `preview:cloudflare` and the CI dry run.
- Production remains on AWS Amplify app `d1j8mvw9hg41u1`, which builds `main` from `amplify.yml`. Keep its build aligned with CI. A later, separately authorized domain cutover requires CUNY DNS and Cloudflare zone/route readiness; then remove the obsolete Amplify path. This preview setup does not authorize DNS, plan, or email changes.
- Request-access authentication and intake remain restricted to the canonical website origin. Do not broaden Doorway CORS or identity origins for this preview. Test those interactions locally with the existing explicit fixtures and verify the real flow on the canonical site.
- Moved pages get permanent redirects on both hosts. `public/_redirects` deploys with the Cloudflare build. Amplify ignores that file: its rules live in the app settings, and `amplify-redirects.json` is the complete rule set to apply after changing it (`aws amplify update-app --app-id d1j8mvw9hg41u1 --custom-rules file://amplify-redirects.json`; the call replaces every rule, so the file keeps the existing not-found rule last). `tests/site_routes_test.py` fails the build if the two files disagree or a forwarding page has no rule. It also requires every indexable page to be its own canonical and in the sitemap, and every internal link to end in `/` so crawlers do not record redirects.
- After a build-toolchain change, verify the deployment that currently serves production succeeded. A passing GitHub check alone does not prove the site deployed.

**Data Layer:**
Pages pull content from two sources:
- `src/content/pages/*.md` — Astro content collections for prose-heavy pages (about, contact). Loaded via `getEntry('pages', 'slug')` with `.render()` for markdown body and `.data` for frontmatter fields.
- `src/data/*.json` — JSON files for structured/list data (team, events, resources, homepage, request-access, faq, ticketing). Loaded via `fs.readFileSync` in Astro frontmatter:
```javascript
import fs from 'node:fs';
import path from 'node:path';
const jsonPath = path.join(process.cwd(), 'src/data/filename.json');
const data = JSON.parse(fs.readFileSync(jsonPath, 'utf-8'));
```
- Some pages (tools, guides) have content inline in the `.astro` file rather than in JSON — edit the page directly.
- `src/content/blog/*.md` — Blog posts (Astro content collection). Filename = slug. Rendered by `src/pages/blog/[slug].astro`, listed by `src/pages/blog/index.astro`.
- `src/content.config.ts` — Collection schemas. The `pages` collection is passthrough (flexible frontmatter); the `blog` collection is strict-typed: requires `title`, `description`, `pubDate`, `authors` (string array); optional `tags`, `draft`, and `newsletter` (default `true`).

**Key Files:**
- `src/layouts/BaseLayout.astro` - Main layout wrapper (Header, Footer, fonts, favicon)
- `src/components/` - Header.astro, Footer.astro
- `src/pages/` - Route pages (index, about, tools, team, contact, request-access, events, resources, models, guides)
- `src/pages/models.astro` - Live Model API catalog with search and capability filters
- `src/scripts/model-availability.ts` - Public Gateway catalog parsing, Featured ordering, filtering, rendering, and API ID copying; render each canonical row once with its exact API ID, preserve specifications and unknown prices
- `src/scripts/model-compare.ts` - Side-by-side comparison of up to four registry models; selection persists in repeated `compare` query parameters, renders only catalog facts, and marks a lowest token price only when every compared price is a standard rate
- `src/pages/models/guide.astro` - Guide to the live registry, factual specifications, and token prices; it never names the provider serving a model
- Gateway owns optional sourced `model_name` and `specifications` plus the `recommended`, `tier`, and numeric `order` fields that drive Featured cards. Render available facts directly from the catalog, without static identity matching or an allowlist. A Featured model remains in the full registry because recommendation changes prominence, not availability. Malformed optional metadata, including recommendation metadata, must not remove valid models. Gateway owns canonical identity; do not group rows, normalize IDs, or display native alternatives.
- `tailwind.config.mjs` - Color palette and theme configuration

**Tailwind Content Scanning:**
The Tailwind content glob includes `.json` files: `'./src/**/*.{astro,html,js,jsx,md,mdx,svelte,ts,tsx,vue,json}'`. This is required because some JSON data files contain Tailwind class names (e.g., `bg_class` in team.json). If you add Tailwind classes in JSON data, they will be picked up automatically.

**External Tool URLs:**
- Open WebUI: https://chat.ailab.gc.cuny.edu/
- Tools subdomain: https://tools.ailab.gc.cuny.edu/ (media, notebook, agent-studio, site-studio, pdf-accessibility, bibliography)

**Blog:**
- Staging/publish workflow: commit new posts with `draft: true` and a future `pubDate`; on publish day, flip `draft: false` and push.
- Both `index.astro` and `[slug].astro` filter `!data.draft`, and `rss.xml` excludes drafts — so a `draft: true` post is hidden from the index, its own URL, and the feed. To preview locally, temporarily set `draft: false`.
- The home page's "From the blog" section shows the three newest published posts, so a new post appears there without another edit. Its heading and link text are in `src/data/homepage.json`; `src/lib/blog.ts` holds the post query and the date and author formatting shared by every blog listing.
- Tags are clickable: `src/pages/blog/tags/[tag].astro` builds one archive per unique tag from non-draft posts. Keep tags URL-safe kebab-case because the tag value is used as the route parameter.
- `src/pages/blog/feed.json.js` builds `/blog/feed.json`, a JSON Feed 1.1 of published posts beside `/rss.xml`. Each item carries `_cail.newsletter` from the post's `newsletter` frontmatter. The blog email service (`cail-blog-subscribe` Worker) polls this feed and mails new posts to subscribers, so keep item `id`s stable (they are the post URLs) and set `newsletter: false` on a post that should not be emailed. Renaming a published post's slug changes its id, so the service sees it as new. Back-dating a post more than 14 days also keeps it out of email.
- `src/components/BlogSubscribe.astro` is the "Subscribe by email" button beside "Subscribe via RSS", in the blog index hero and after each post's tags; it opens the sign-up form (`BlogSubscribeForm.astro`) in a modal `<dialog>`. Use it once per page. Its settings are in `src/data/blog-subscribe.json`. It went live on December 14, 2026. Setting `enabled` to `false` removes it and its script from the build. The form loads Turnstile only when someone focuses it, sends `{email, turnstileToken}` with the `blog_subscribe` action, and announces results in a `role="status"` region. Its "How your address is handled" disclosure lists `privacy_details`: each line must stay true of the Worker's code (see its README), and the owner approves changes to the wording; make no legal or policy claims on CUNY's behalf.
- `src/pages/subscribe/confirm.astro` and `src/pages/subscribe/unsubscribe.astro` (`src/components/SubscribeLinkPage.astro`) are the pages emailed confirm and unsubscribe links open, as `/subscribe/confirm/#id=…&token=…`. The token stays in the fragment so it never reaches the server's logs or a Referer. Nothing happens on load; the button POSTs `{id, token}` to `confirm_url` or `unsubscribe_url`. They ship in every build (harmless without a link), pass `noindex` and `analytics={false}` to `BaseLayout`, and are filtered out of the sitemap in `astro.config.mjs`; `tests/site_routes_test.py` enforces all three. Never add analytics or third-party scripts to them. `tests/blog_subscribe_browser.py` checks it against a separate preview build: `CAIL_BLOG_SUBSCRIBE_PREVIEW=1 bun run build --outDir dist-subscribe`, served at `CAIL_TEST_BASE` (CI uses `python3 -m http.server 4322`). Never set that variable for a production build.
- `[slug].astro` gives post images (`.post-content figure img`) a click-to-enlarge lightbox via a native `<dialog>` (Esc/backdrop/button to close). Images are already clickable — don't reinvent it. Top-of-post media uses `<figure>`/`<figcaption>`.

**Color System (tailwind.config.mjs):**
- `vibrant-600` (#3268D8) - Accessible blue links and primary CTA buttons
- `vibrant-700` (#2A6FB8) - Button hover states
- `cuny-blue` (#1D3A83) - Hero section backgrounds
- `neutral-stone` (#333333) - Body text
- `neutral-cream` (#FAFCF8) - Page backgrounds

**Fonts:**
- Display: Outfit (headings via `font-display`)
- Body: Inter (via `font-sans`)

**Page Pattern:**
All inner pages share the same hero: dark `cuny-blue` gradient background with a subtle SVG cross pattern overlay, then alternating `bg-white` / `bg-neutral-cream` section blades below.

**Accessibility:**
All changes must be accessible. Every interactive element needs: `aria-label` on icon-only buttons, `aria-expanded` on toggles, `aria-hidden="true"` on decorative SVGs, `role="tab"`/`role="tabpanel"` on tab interfaces, and `aria-pressed` on toggle filters. The site has a skip-to-content link in BaseLayout — preserve it. Test that new components are keyboard-navigable and screen-reader friendly.

**Client-side Scripts:**
Use `<script is:inline>` for vanilla JavaScript. Avoid TypeScript syntax in inline scripts.

**Astro Styles:**
Use `<style is:global>` when CSS selectors need to target dynamically generated elements or work across component boundaries (e.g., markdown-rendered content, hover tooltips). When rendering markdown via `<Content />`, the generated HTML won't have Tailwind classes — use global CSS with explicit `font-family` declarations to ensure fonts inherit correctly.

**Images:**
- Tool screenshots in `public/images/tools/` — avoid `screenshot-*.png` prefix (blocked by `.gitignore`); use `tool-` or `demo-` prefix instead
- Team photos in `public/images/team/` — resize to max 800px width (`sips -Z 800 filename.jpg`)
- Partner logos in `public/images/partners/`
- Animated GIFs from screenshots: `magick -delay 250 -loop 0 frame1.png frame2.png frame3.png output.gif` (2.5s per frame)

## Search Console check

`.github/workflows/search-console.yml` runs every Monday and on demand. `tools/search_console_check.py` asks Google's URL Inspection API about every URL in the live sitemap and keeps one issue, "Search Console: pages need attention", open while any of these hold:

- Google picks a canonical other than the one the page declares.
- A fetch fails (404, soft 404, server error).
- Indexing is blocked by noindex or robots.txt.
- Google crawled a page more than 30 days ago and still left it out.
- The sitemap itself has errors.

It closes the issue when a run comes back clean. Pages Google has not reached yet are listed in the run summary without alerting. Addresses outside the sitemap (trailing-slash redirects, truncated links posted elsewhere) are never inspected. `tests/search_console_check_test.py` covers the classification.

The job authenticates with workload identity federation and holds no key. It is skipped until two repository variables exist: `GCP_WORKLOAD_IDENTITY_PROVIDER` (the provider's full resource name) and `GCP_SEARCH_CONSOLE_SERVICE_ACCOUNT` (the service account email). One-time setup in a Google Cloud project:

```bash
PROJECT=<project-id>; NUMBER=$(gcloud projects describe $PROJECT --format='value(projectNumber)')
gcloud services enable searchconsole.googleapis.com iamcredentials.googleapis.com --project $PROJECT
gcloud iam service-accounts create cail-search-console --project $PROJECT
gcloud iam workload-identity-pools create github --project $PROJECT --location global
gcloud iam workload-identity-pools providers create-oidc cail-website --project $PROJECT \
  --location global --workload-identity-pool github --issuer-uri https://token.actions.githubusercontent.com \
  --attribute-mapping google.subject=assertion.sub,attribute.repository=assertion.repository \
  --attribute-condition "assertion.repository == 'CUNY-AI-Lab/CUNY-AI-Lab-website'"
for role in roles/iam.workloadIdentityUser roles/iam.serviceAccountTokenCreator; do
  gcloud iam service-accounts add-iam-policy-binding cail-search-console@$PROJECT.iam.gserviceaccount.com \
    --project $PROJECT --role $role \
    --member "principalSet://iam.googleapis.com/projects/$NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/CUNY-AI-Lab/CUNY-AI-Lab-website"
done
```

Then, in Search Console, add the service account email as a **Full** user of the `https://ailab.gc.cuny.edu/` property; restricted users get only part of URL Inspection. The workflow requests only the `webmasters.readonly` scope, so it cannot change Search Console settings. Set the two variables, then run the workflow once by hand (`gh workflow run search-console.yml`).
