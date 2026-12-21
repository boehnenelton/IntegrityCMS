# IntegrityCMS V468 / PKG135 - Deep Audit, Hardening & Red-Team Report
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

Scope: full app tier (`src/infra|domain|services|web`, CLI, launcher, build output). The vendored `libraries_105` was reviewed only where the app calls it (path guard, MTV routes); the AI_Core/Graphics/EBook families are not reachable from the admin surface and were not audited line-by-line.
Method: manual review, bandit, a dynamic XSS-canary fuzz (every user-controlled field of all 18 entities, real build, DOM-parsed output), and 13 new regression tests. Baseline 174/174 tests; now 187/187, `cms_cli.py lint` and `build` clean.

## Verified strong (no change needed)
- Public-site output escaping: **0 executable constructs** from payloads in any field (titles, bodies, nav/social/ad URLs, JSON link fields, video URLs, spec metadata). `javascript:`/`data:` URLs neutralized to `#`; `{{ }}` template injection neutralized; no inline script/style in output.
- CSRF (synchronizer token + Origin/Referer), Host allowlist, constant-time token compare, symlink-aware theme/path confinement, `_safe_next_url`, ZIP-slip/symlink/bomb limits on app ZIPs, media extension allowlist + `sandbox` CSP on served assets.

## Findings fixed
| ID | Sev | Finding | Fix |
|---|---|---|---|
| AH-01 | Med | `base_url` validator (claimed fixed in V462 RT-03) still accepted `https://x/"><script>`; flowed into robots.txt, sitemap, feeds | `normalize_base_url()` fail-closed; used by route and by `resolve_public_base_url()` |
| AH-02 | High (availability) | Empty/corrupt lock file = **permanent** "operation active" (crash between create and write); `EPERM` treated as dead and lock stolen; lock removed even if not ours | Grace+age healing, EPERM=alive, nonce-checked release |
| AH-03 | High (data loss) | Factory reset `rmtree`d all content with no backup; failure mid-bootstrap left an empty slot | Move-aside backup (`tmp/reset_backups`, keep 2) + automatic rollback |
| AH-04 | Med | wrangler inherited full env (admin token, GitHub token, AI keys) | Allowlisted env |
| AH-05 | Med | GitHub bearer replayed across redirects (urllib), unbounded response, non-list/dict responses crash, imported `homepage`/`html_url` stored unvalidated | Same-host redirect handler, 2 MiB cap, shape checks, `sanitize_url`, clipping |
| AH-06 | Med | Preview server single-threaded (one stalled client freezes it), directory listing on, no Host check | Threaded, 404 listing, loopback Host only, nosniff |
| AH-07 | Med | Concurrent same-slug app upload: `shutil.move` nests dir, loser's rollback **deletes winner's bundle**; zipped folders unusable; case-colliding entries | Write-locked check+publish, flatten, junk skip, collision reject |
| AH-08 | Med | pdf/mp4/zip/json/etc. accepted with no content check; 25-50 MP images only warned; non-atomic writes left orphans | Signature checks, warning=error, `.part`+`os.replace`, cleanup on DB failure |
| AH-09 | Low | Site ZIP built fully in RAM (OOM risk on phones); `promote_staging_dir` could delete the only copy when rollback failed | Spooled temp file; delete prev only after success |
| AH-10 | Med | No CSP/security headers on the published site (sanitizer was sole XSS defense) | `_headers` emitted (Cloudflare Pages/Netlify): `script-src 'self'`, nosniff, referrer, permissions; standalone apps get their own policy |
| AH-11 | Low | Random session key per process: restarts/multi-worker invalidate open forms | Persistent 0600 key |
| AH-12 | Low | Unhandled exceptions fell to default handler | Opaque 500 + request id |
| AH-13/14/15 | Low | Admin CSP lacked base-uri/form-action/object-src; query-string flash accepted arbitrary class/length (UI spoofing); control chars in logged paths (log forging) | Tightened CSP + COOP/CORP, closed flash levels + cap, `_log_safe` |

## Open / accepted risks (not changed - need your decision)
1. **No built-in login.** With no `INTEGRITY_CMS_ADMIN_TOKEN` the admin is unauthenticated on loopback (any local process/user can drive it). With the token set, auth is header-only, so a plain browser cannot use the UI (needs a header-injecting proxy). Recommended next step: `/login` form that exchanges the token for a session. This is a feature, not a patch, so I left it.
2. **Flash messages are still URL-borne** (now sanitized/capped, but spoofable text). Moving to session flashes touches ~14 call sites and tests.
3. **Standalone apps are trusted code** served on the site origin. `_headers` limits blast radius only partly (apps need scripts). Use a separate domain for untrusted bundles.
4. **Video embeds** accept any https host (sandboxed iframe). Consider a host allowlist (YouTube/Vimeo).
5. **EXIF/GPS** in uploaded photos is published as-is. Safe stripping needs orientation handling; recommended as an opt-in.
6. Lock staleness still has a small TOCTOU window between two processes; true fix is `flock` (not reliable on SD-card filesystems).
7. Reset API (JSON) accepts `confirm_reset=yes` without the typed slot key (documented contract, relied on by tests; browsers are CSRF-protected and must type the slot).
8. `_headers` is honored by Cloudflare Pages/Netlify only; other hosts need the same headers configured manually.
