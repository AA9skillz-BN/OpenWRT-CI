# ZWRT Wave 4 社区最佳实践与安全/体验深度打磨 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Polish and release the final 2 Wave 4 plugins (`luci-app-zwrt-ai v1.2.0` and `luci-theme-zwrt v2.8.0`), eliminating all audited P0 security/musl/BusyBox/XSS/blocking defects, landing 2025–2026 community best practices and full 13-plugin ecosystem cohesion, and syncing `OpenWRT-CI/Profiles/packages.lock.json`.

**Architecture:** `luci-app-zwrt-ai` is upgraded across two cleanly bounded commits—Task 1 hardens `zwrt-ai.uc`, `acl.d`, and `Makefile` (exclusive `0600` temp files, musl POSIX ERE, BusyBox `dmesg`, strict SSRF/redaction, async `chat_start`/`chat_poll`/`chat_cancel` + `test_connection`, Anthropic/reasoning adapters, and real Wave 1–3 zero-fork telemetry) with real local HTTP mock CI, while Task 2 upgrades `drawer.js`, `overview.js`, and `ai.css` (safe DOM Markdown, copy/export, IME guard, 6-axis precision, zero `backdrop-filter`). `luci-theme-zwrt` is similarly split—Task 3 hardens `acl.d`, `config.uc`, `zwrt-theme.uc`, `.ut` templates, `Makefile` `prerm`, and `build_bundle.py` (2-step magic-byte `wp_commit`, `</script>` escaping, musl regexes, `lstat`, `save` precedence, `amoled`), while Task 4 upgrades `menu-zwrt.js`, `zw-ui.js`, `settings.js`, `firewall.js`, `nft-flow.js`, CSS layers, `manifest.webmanifest`, and rebuilt bundles. Task 5 runs one fresh `pro` cross-repo review, Linux `ucode` CI, 2 GitHub Releases, and `OpenWRT-CI` lock sync.

**Tech Stack:** OpenWrt `ucode` C runtime (`fs`/`uci`), `.ut` templates, BusyBox `sh`/`grep`, `curl -K`, LuCI JS (`rpc`/`ui`/`request`/`view`/`baseclass`), CSS3 + `scripts/build_bundle.py`, Python `unittest` (+ local `http.server`), Node.js (`--check` + behavioral harness), GitHub Actions Linux `ucode` CI.

**Spec:** `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-27-zwrt-community-polish-wave4-design.md`

## Global Constraints

- Never touch live router `192.168.88.1`; all validation runs locally (`unittest`, `node`, `make`, `build_bundle.py`) and in GitHub Actions Linux `ucode` CI.
- Zero new resident daemons, zero external CDN/Google Fonts URLs, maintain `PKGARCH:=all` on both packages.
- Explicit core OpenWrt `DEPENDS`: `luci-app-zwrt-ai` (`+luci-base +rpcd-mod-ucode +ucode-mod-fs +ucode-mod-uci +curl +ca-bundle`); `luci-theme-zwrt` (`+luci-base +rpcd-mod-ucode +ucode-mod-fs +ucode-mod-uci`).
- OpenWrt musl `ucode` C runtime: NO `/\x00/`, NO PCRE `(?:`/`+?`/`*?`/`??`, NO GNU regex escapes `\b`/`\s`/`\d`/`\w`, NO JS string prototype methods (`.toUpperCase()`/`.toLowerCase()`/`.startsWith()`/`.endsWith()`/`.includes()`), NO legacy octal `0600` (use decimal `384`/`448`/`493`), NO lexical forward-references (declare functions before callers), guard `int()`/`json()` `NaN`.
- Security: NEVER pass API keys/tokens on `curl`/`sh` argv; NEVER use `writefile(path, data, 0600)` (3rd arg is byte limit!); NEVER render LLM Markdown via `innerHTML`; NEVER allow `cgi-io` direct writes to `/www/luci-static/zwrt/wallpapers/*`; NEVER break out of `<script>` in `.ut` templates.
- `luci-theme-zwrt` CSS/JS changes MUST run `python3 scripts/build_bundle.py` and pass `python3 scripts/build_bundle.py --check`.

## Review Focus

1. **RF-1 (`zwrt-ai` exclusive `0600` full-body writes, musl POSIX ERE & SSRF/redirect defense)**: Live `chat` / `chat_start` writes >2 KB JSON untruncated via `open(path, 'wx', 384)` inside `0700` dir (never `writefile(..., 0600)`), enforces `0o600` on temp files & `/etc/config/zwrt_ai`, uses zero `\b`/`\s`/`\d`/`\w` regexes, blocks `169.254.*`/`0.0.0.0`/`0x7f000001`/`::ffff:*`/loopback `:80`/`:443`/public `http://`/redirects (`--max-redirs 0`), and always cleans up temp files in `try/finally`. (Pinned in Task 1.)
2. **RF-2 (`zwrt-ai` async non-blocking job lifecycle, multi-provider & Wave 1–3 producer schemas)**: `chat_start` returns `<job_id>` immediately without blocking `rpcd`, `chat_poll` handles `running`/`done`/`error` + HTTP `401`/`429`/HTML/malformed JSON + cleans job dir on terminal state, `chat_cancel` terminates only the matching PID; Anthropic `/v1/messages` gets `x-api-key` + `user`-first coalesced turns (cap 16); reasoning models omit `temperature`; snapshot reads real producer keys (`mode_effective`/`actual_duty`, `pending_count`/`critical_count`, `update`/`latest`, `data.updates_count`, `fm350.cache.status` skipping line-1 timestamp with 180s freshness). (Pinned in Task 1.)
3. **RF-3 (`zwrt-ai` XSS-free DOM Markdown, UI-only history isolation & zero-`backdrop-filter` CSS)**: `renderMarkdownNodes` uses strictly `E()` DOM nodes (rejecting `javascript:` links, escaping HTML entities); error/snapshot UI entries are never sent to LLM API; CJK IME `isComposing` does not trigger send; `computeHealthScores` does not false-warn standby 5G or missing DNS/RAM; `ai.css` has zero `backdrop-filter` and works in dark/320px viewports. (Pinned in Task 2.)
4. **RF-4 (`luci-theme-zwrt` 2-step magic-byte `wp_commit`, `</script>` template XSS & `prerm` safety)**: `acl.d` restricts `cgi-io` strictly to `/tmp/zwrt-wp-stage.bin` (no `/www` write, no `write.uci`); `wp_commit` rejects symlinks (`lstat`), >12 MB files, and forged `.svg`/`.html` renamed `.png` via magic bytes, copies across filesystems atomically, and unlinks stage file in `try/finally`; `header.ut` escapes `</` inside `<script>` JSON; `sysauth.ut` escapes `auth_fields`; `clampBlur('abc') == '14'`; `save` preserves URL precedence and rejects overlong URLs; `readTelemetry` uses musl `[ \t]+` and 8-col CPU; `Makefile` `prerm` restores fallback theme safely. (Pinned in Task 3.)
5. **RF-5 (`luci-theme-zwrt` throwing-`sessionStorage` resilience, AMOLED/WCAG/safe-area, Wave 1–3 `⌘K` & bundle sync)**: All `sessionStorage` reads/writes in `menu-zwrt.js` and `firewall.js` survive throwing getters; `amoled` pure-black mode works anti-FOUC; mobile safe-area top/left/right & WCAG contrast pass; external `https://` presigned wallpaper URLs are NOT modified by `zwWpUtil.stamp()`; `firewall.js` renders real error state on UCI failure; `build_bundle.py --check` passes with synced `.min.css` & `.gz` sidecars. (Pinned in Task 4.)

---

### Task 1: `luci-app-zwrt-ai` Backend, ACL, Packaging & Live HTTP Mock CI (`v1.2.0` Part 1)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ai/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ai/root/usr/share/rpcd/acl.d/luci-app-zwrt-ai.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ai/root/usr/share/rpcd/ucode/zwrt-ai.uc`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ai/tests/test_ai.py`

**Interfaces:**
- Consumes:
  - `/tmp/zwrt-fan/state.json` (`ts`, `mode_effective`, `actual_duty`/`target_duty`, `rpm`, `peak_temp`) from `zwrt-fancontrol`.
  - `/tmp/fm350.cache.status` (line-1 epoch timestamp + JSON `.status.{signal,pdp,temperature}`) from `zwrt-fm350`.
  - `/tmp/zwrt-fix-cache.json` (`pending_count`, `critical_count`), `/tmp/zwrt-ota-check.json` (`update`, `latest`), `/tmp/zwrt-store-hotlist-cache.json` (`data.updates_count`), UCI `zwrt_wizard.main` (`completed`, `role`).
- Produces:
  - `luci.zwrt_ai.get_config` (`version: '1.2.0'`, `has_api_key`, `api_key_masked` safe for `<12` chars).
  - `luci.zwrt_ai.save_config` returning `{ ok: true, has_api_key, api_key_masked }` (or `{ ok: false, error }`).
  - `luci.zwrt_ai.snapshot` returning extended `device.cpu_cores`, `wan.v6_default_route`, `fan.{mode,duty,rpm,cpu_temp_c}`, `modem_5g` (freshness-checked), `ecosystem.{fix_pending,fix_critical,ota_update,ota_latest,store_updates,wizard_completed,wizard_role}`, and POSIX-redacted `dmesg_errors`.
  - `luci.zwrt_ai.chat_start({ messages, attach_snapshot }) -> { ok, job_id }`
  - `luci.zwrt_ai.chat_poll({ job_id }) -> { ok, status: 'running'|'done'|'error', elapsed_sec?, reply?, reasoning?, model?, http_code?, error?, detail? }`
  - `luci.zwrt_ai.chat_cancel({ job_id }) -> { ok, cancelled }`
  - `luci.zwrt_ai.test_connection({}) -> { ok, http_code, latency_ms, model, error?, detail? }`
  - `luci.zwrt_ai.chat({ messages, attach_snapshot })` (backward-compatible sync wrapper).

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-ai/tests/test_ai.py`**
  - Update version expectations to `1.2.0`; assert `Makefile` includes `+ucode-mod-fs` and `+ucode-mod-uci`; assert `acl.d` keeps `read` strictly `["get_config", "snapshot"]` and adds `chat_start`, `chat_poll`, `chat_cancel`, `test_connection` to `write`.
  - Add static musl POSIX ERE & security guards on `zwrt-ai.uc`: forbid `\b`, `\s`, `\d`, `\w`, `(?:`, `+?`, `*?`, `writefile(..., 0600)`, `dmesg -l`, `-L`, and JS string methods; assert `open(..., 'wx', 384)`, `--max-redirs`, `0`, `--proto`, `=http,https`, and `<router_telemetry_json_untrusted>` exist.
  - **RF-1 & RF-2 `ucode` behavioral tests (run in Linux CI)**:
    1. `isSafeEndpoint` rejects `http://169.254.169.254/`, `http://127.0.0.1/`, `http://127.0.0.1:80/`, `http://0.0.0.0:11434/`, `http://0x7f000001:11434/`, `http://[::ffff:169.254.169.254]/`, `http://api.openai.com/v1/chat/completions`, `https://user:pass@api.openai.com/v1`, trailing `\`, and control chars; accepts `https://api.deepseek.com/v1/chat/completions`, `http://127.0.0.1:11434/v1/chat/completions`, and `http://192.168.1.10:11434/v1/chat/completions`.
    2. `redactText` masks colon/dash MACs, adjacent 15-digit IMEIs, public IPv4 (`1.2.3.4`) while preserving `192.168.1.1`/`127.0.0.1`, public IPv6 (`240e:1234::1`), `Bearer secret123`, `sk-abcdef1234567890`, and `password=myPass123`.
    3. `save_config` rejects `timeout_sec='abc'` (`NaN` coerced safely to `45`), rejects `api_key` containing `\`, preserves existing key on blank submission, clears on `clear_key=true`, returns updated `has_api_key`/`api_key_masked`, and handles `c.commit()` returning `false`.
    4. `snapshot` parses `/proc/meminfo` (musl `[ \t]+`), `/proc/stat` `cpu_cores`, `/proc/net/ipv6_route`, `/tmp/zwrt-fan/state.json` (`mode_effective`/`actual_duty`/`rpm`/`peak_temp`), `/tmp/fm350.cache.status` (fresh vs stale line-1 epoch timestamp), and Wave 2 `/tmp/zwrt-fix-cache.json`, `/tmp/zwrt-ota-check.json`, `/tmp/zwrt-store-hotlist-cache.json` (`data.updates_count`), UCI `zwrt_wizard`.
    5. **Live local Python `http.server` E2E test** (`ZWRT_AI_EXEC_HTTP=1` + `ZWRT_AI_RUN_DIR`):
       - Sends a >2.5 KB chat payload → asserts server receives complete untruncated valid JSON (proving `writefile(..., 0600)` truncation is gone), verifies temp run dir mode `0o700` and zero leftover temp files after completion.
       - Exercises Anthropic `/v1/messages` (asserts `x-api-key` header, top-level `system`, `user`-first coalesced turns) and reasoning model `deepseek-reasoner` (asserts `temperature` omitted and `reasoning_content` returned).
       - Exercises HTTP `401`, HTTP `429`, HTML `502` error page, and malformed JSON → asserts structured Chinese errors (no `[object Object]` or raw HTML).
       - Exercises async `chat_start` → `chat_poll` (`running` → `done`) and `chat_start` → `chat_cancel` (delayed response cancelled cleanly and job dir removed) and `test_connection`.

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-ai`
  - Expected: FAIL on new v1.2.0 contract assertions.

- [ ] **Step 3: Implement backend, ACL & Makefile changes in `luci-app-zwrt-ai`**
  - Update `Makefile`, `acl.d/luci-app-zwrt-ai.json`, and `root/usr/share/rpcd/ucode/zwrt-ai.uc` per Spec §5.1.A & §5.1.B.

- [ ] **Step 4: Run tests to verify GREEN and commit**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-ai`
  - Expected: PASS (`ucode` tests queued for Linux CI).
  - Commit: `feat(backend): fix writefile truncation/perms, musl regexes, SSRF, async chat & Wave 1-3 telemetry (v1.2.0)`

---

### Task 2: `luci-app-zwrt-ai` Frontend UX, Safe DOM Markdown, 6-Axis Precision & Clean CSS (`v1.2.0` Part 2)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ai/htdocs/luci-static/resources/zwrt-ai/drawer.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ai/htdocs/luci-static/resources/view/zwrt-ai/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ai/htdocs/luci-static/resources/zwrt-ai/ai.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ai/tests/test_ai.py`

**Interfaces:**
- Consumes: Task 1 `luci.zwrt_ai.{get_config,save_config,snapshot,chat_start,chat_poll,chat_cancel,test_connection}` and extended `snapshot` fields.
- Produces: Safe DOM-only Markdown rendering (`renderMarkdownNodes`), async chat with Cancel + elapsed timer, `.md`/`.json` report export, zero-`backdrop-filter` `ai.css` (`?v=1.2.0`), and `Alt+A` + `zwrt:open-ai` drawer triggers.

- [ ] **Step 1: Write failing frontend & CSS tests in `luci-app-zwrt-ai/tests/test_ai.py`**
  - Assert ZERO `backdrop-filter` in `ai.css`, balanced braces, zero `#333`/`#e6e6e6`, `minmax(min(100%, 300px), 1fr)` mobile grid, `100dvh`, `safe-area-inset-bottom`, `[data-aurora-theme="dark"]` / `prefers-color-scheme: dark`, `?v=1.2.0` in `drawer.js` & `overview.js`.
  - **RF-3 Node behavioral tests**:
    1. `renderMarkdownNodes` converts headings, bold, inline code, fenced code blocks (with copy button), lists, and `https://` links (`rel="noopener noreferrer"`) strictly via `E()`, while rejecting `javascript:alert(1)` links and rendering `<script>alert(1)</script>` as inert text (zero `innerHTML`).
    2. `buildApiMessages(history)` strips `uiOnly: true` error/snapshot items, slices to max 16, drops leading `assistant`, and preserves valid `user`/`assistant` alternation.
    3. `computeHealthScores` returns `ok` (not capped at 70) when wired WAN is healthy + 5G is standby; treats `dns.upstream_count == null` or missing `memory.MemTotal` as unprobed instead of `0`/100% RAM; does not penalize Firewall for unrelated USB dmesg warnings; displays `probedCount/6`.
    4. Contract assertions on `drawer.js` (`ev.isComposing`, `Alt+A`, `chat_start`, `chat_poll`, `chat_cancel`, `exportReport`, `aria-expanded`) and `overview.js` (`deepseek-reasoner`, `anthropic`, `test_connection`, `ui.addNotification`, `.catch(`).

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-ai`
  - Expected: FAIL on new frontend/CSS tests.

- [ ] **Step 3: Implement `drawer.js`, `overview.js`, and `ai.css` upgrades**
  - Apply all Spec §5.1.B & §5.1.C changes cleanly.

- [ ] **Step 4: Run tests to verify GREEN and commit**
  - Run: `node --check htdocs/luci-static/resources/zwrt-ai/drawer.js && node --check htdocs/luci-static/resources/view/zwrt-ai/overview.js && python3 -B -m unittest discover -s tests -v`
  - Expected: PASS (`OK`, `ucode` test runs in Linux CI).
  - Commit: `feat(ui): safe DOM markdown, async cancel, connection test, 6-axis precision & clean CSS (v1.2.0)`

---

### Task 3: `luci-theme-zwrt` Security Backend, Templates, `prerm` & `build_bundle` (`v2.8.0` Part 1)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/root/etc/uci-defaults/30_luci-theme-zwrt`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/root/usr/share/rpcd/acl.d/luci-theme-zwrt.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/root/usr/share/ucode/luci/zwrt/config.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/root/usr/share/rpcd/ucode/zwrt-theme.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/ucode/template/themes/zwrt/header.ut`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/ucode/template/themes/zwrt/sysauth.ut`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/ucode/template/themes/zwrt/footer.ut`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/scripts/build_bundle.py`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/tests/test_theme.py`

**Interfaces:**
- Consumes: `/tmp/zwrt-wp-stage.bin` uploaded by `settings.js` via `cgi-io`.
- Produces:
  - `luci.zwrt_theme.wp_commit({ name, target }) -> { ok, name?, config?, wallpapers?, error? }`
  - `luci.zwrt_theme.save` rejecting non-empty invalid URLs (`{ ok: false, error: 'invalid_url' }`) and preserving URL precedence over `pc_wallpaper`/`mobile_wallpaper`.
  - Shared validators exported by `luci.zwrt.config` (including `mode: 'amoled'`, fixed `clampBlur`, hardened `validCustomUrl`, `lstat()`).
  - `header.ut` anti-FOUC `data-amoled="true"`, XSS-safe `safeJson`, and relative-only `zwWpUtil.stamp()`.

- [ ] **Step 1: Write failing tests in `luci-theme-zwrt/tests/test_theme.py`**
  - Update version to `2.8.0`; assert `Makefile` includes `+ucode-mod-fs`, `+ucode-mod-uci`, and `Package/$(PKG_NAME)/prerm` (safely resetting `mediaurlbase`); assert `acl.d` removes `"/www/luci-static/zwrt/wallpapers/*"` and `write.uci`, adds `"/tmp/zwrt-wp-stage.bin": ["write"]` and `"wp_commit"`; assert `30_luci-theme-zwrt` initializes `density` & `aurora_motion`; assert static musl POSIX ERE guards (NO `\b`/`\s`/`\d`/`\w`) on all `.uc`/`.ut` files; test `build_bundle.py` minifier with an apostrophe inside a CSS comment (`/* don't break */`).
  - **RF-4 `ucode` behavioral & template render tests (run in Linux CI without stripping `luci.zwrt.config` import!)**:
    1. Load real `luci.zwrt.config` + `zwrt-theme.uc` via `-L`: assert `clampBlur('abc') == '14'`, `validMode('amoled') == 'amoled'`, `validCustomUrl('https://a.test/{x}') == ''`, `save({ pc_url: 'https://a.test/1.jpg', pc_wallpaper: 'old.jpg' })` clears `pc_wallpaper`, and `save({ pc_url: 'https://a.test/' + 'a'*510 })` returns `{ ok: false, error: 'invalid_url' }`.
    2. `wp_commit` (against temp wallpaper dir via env override `ZWRT_THEME_WP_DIR` / `ZWRT_THEME_STAGE_FILE`): accepts valid PNG magic bytes (`\x89PNG\r\n\x1a\n...`), rejects `.svg`/`.html` masquerading as `.png` (`invalid_image_magic`) and unlinks stage file, rejects symlink stage file, rejects >12 MB stage file.
    3. `readTelemetry` parses `/proc/stat` with musl `[ \t]+` and sums only columns 1..8 (excluding `guest`/`guest_nice` columns 9..10).
    4. Render `header.ut` with malicious `hostname = '</script><script>alert(1)</script>'` → assert output does NOT contain raw `</script><script>alert(1)` inside `<script>` block; assert `sysauth.ut` escapes `auth_fields` attributes.

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-theme-zwrt`
  - Expected: FAIL on new v2.8.0 backend/security assertions.

- [ ] **Step 3: Implement backend, templates, `prerm`, `30_luci-theme-zwrt` & `build_bundle.py`**
  - Apply all Spec §5.2.A changes cleanly.

- [ ] **Step 4: Run tests to verify GREEN and commit**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-theme-zwrt`
  - Expected: PASS (`ucode` tests queued for Linux CI).
  - Commit: `feat(backend): add 2-step magic-byte wp_commit, template XSS guards, musl telemetry, amoled & prerm (v2.8.0)`

---

### Task 4: `luci-theme-zwrt` Frontend Resilience, AMOLED/WCAG/Safe-Area CSS, Wave 1–3 `⌘K` & Bundle Sync (`v2.8.0` Part 2)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/htdocs/luci-static/resources/menu-zwrt.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/htdocs/luci-static/zwrt/zw-ui.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/htdocs/luci-static/resources/view/zwrt/settings.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/htdocs/luci-static/resources/view/zwrt/firewall.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/htdocs/luci-static/resources/zwrt-theme/nft-flow.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/htdocs/luci-static/zwrt/css/{tokens,layout,navigation,components,wallpaper,dark,responsive,login}.css`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/htdocs/luci-static/zwrt/manifest.webmanifest`
- Rebuild: `zwrt.min.css`, `zwrt.min.css.gz`, `menu-zwrt.js.gz`, `zw-ui.js.gz` via `scripts/build_bundle.py`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/tests/test_theme.py`

**Interfaces:**
- Consumes: Task 3 `luci.zwrt_theme.wp_commit`, `amoled` mode, `header.ut` `zwWpUtil.stamp()`.
- Produces: Synchronized minified CSS + `.gz` bundles passing `scripts/build_bundle.py --check`, throwing-`sessionStorage`-safe navigation/firewall views, full Wave 1–3 `⌘K` palette, AMOLED/safe-area/WCAG CSS.

- [ ] **Step 1: Write failing frontend, CSS & manifest tests in `luci-theme-zwrt/tests/test_theme.py`**
  - Validate `manifest.webmanifest` JSON schema (separate `any` and `maskable` entries) and inclusion in `Makefile` install test.
  - Assert CSS contracts: `:root[data-amoled="true"]` in `tokens.css`; `env(safe-area-inset-top` in `responsive.css` & `login.css`; login card `backdrop-filter` <= `24px` (no `blur(42px)`); no `blur(min(` in `responsive.css`; `background-color:#fff` dark patch in `dark.css`.
  - **RF-5 Node behavioral tests**:
    1. Load `menu-zwrt.js` and `firewall.js` helper snippets under a mocked `globalThis` whose `sessionStorage` getter throws `SecurityError` → assert `loadCachedMenu()`, `saveCachedMenu()`, `readFwCache()`, `writeFwCache()` all degrade gracefully without throwing.
    2. Assert `settings.js` uploads to `/tmp/zwrt-wp-stage.bin` + calls `wp_commit`, validates URL `<= 512`, syncs `window.zwTheme.setMode`, supports `amoled`, and contains zero `window.confirm(`.
    3. Assert `menu-zwrt.js` includes Wave 1–3 ⌘K actions (`zwrt-ota`, `zwrt-files`, `zwrt-pbr`, `zwrt-behav`, `zwrt-turboacc`, `zwrt-fancontrol`, `amoled`, `aurora_motion`), handles `zwrt-store#hot` same-page navigation, guards `ui.menu.load().catch`, and hydrates telemetry from cache immediately; assert `zw-ui.js` uses `requestAnimationFrame` throttling; assert `firewall.js` surfaces UCI load errors instead of false-green banner.

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-theme-zwrt`
  - Expected: FAIL on new frontend/CSS/manifest assertions.

- [ ] **Step 3: Implement JS, CSS & manifest upgrades, then run `scripts/build_bundle.py`**
  - Apply all Spec §5.2.B changes and regenerate `zwrt.min.css` + all 3 `.gz` bundles cleanly.

- [ ] **Step 4: Run all tests + bundle check to verify GREEN and commit**
  - Run: `python3 scripts/build_bundle.py --check && node tests/test_firewall_models.mjs && python3 -B -m unittest discover -s tests -v`
  - Expected: PASS (`OK`, `ucode` tests run in Linux CI).
  - Commit: `feat(ui): harden sessionStorage/upload/firewall UX, add AMOLED/safe-area/WCAG/Wave1-3 ⌘K & sync bundles (v2.8.0)`

---

### Task 5: Wave 4 Cross-Repo Final Review, Linux `ucode` CI, 2 Releases & `OpenWRT-CI` Lock Sync

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Profiles/packages.lock.json`
- Commit: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-27-zwrt-community-polish-wave4-design.md`
- Commit: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/plans/2026-12-27-zwrt-community-polish-wave4.md`

**Interfaces:**
- Consumes: Clean green commits on `luci-app-zwrt-ai` and `luci-theme-zwrt`.
- Produces: 2 GitHub Releases (`v1.2.0`, `v2.8.0`), green Linux `ucode` CI across both repos, updated `OpenWRT-CI/Profiles/packages.lock.json` completing all 13 ZWRT plugins, and green `BUILD-CHECKS.yml`.

- [ ] **Step 1: Dispatch one fresh `pro` cross-repo Final Code Reviewer**
  - Generate unified Wave 4 diff package across both repos; review against Wave 4 Spec + all 5 Review Focus items; fix all Critical & Important findings in ONE RED→GREEN pass; record all Rulings and Deferred Minors in ledger.

- [ ] **Step 2: Push both repos & verify GitHub Actions Linux `ucode` CI 100% green**
  - Push `main` on `luci-app-zwrt-ai` and `luci-theme-zwrt`; watch both CI workflows until 100% `success` (confirming real Linux `ucode` HTTP mock E2E + `wp_commit` + `.ut` XSS render tests pass).

- [ ] **Step 3: Tag & publish 2 Wave 4 GitHub Releases**
  - Annotated tags + `gh release create`: `AA9skillz-BN/luci-app-zwrt-ai v1.2.0` and `AA9skillz-BN/luci-theme-zwrt v2.8.0`.

- [ ] **Step 4: Sync `OpenWRT-CI/Profiles/packages.lock.json`, archive Wave 4 spec/plan & verify `BUILD-CHECKS.yml` green**
  - Update the 2 exact 40-char SHAs in `OpenWRT-CI/Profiles/packages.lock.json`, commit + push `OpenWRT-CI`, watch `BUILD-CHECKS.yml` pass 100% green, delete scratch ledger, verify all 3 repos clean, and deliver exhaustive Wave 4 & full 13-plugin campaign summary (including Rulings & Deferred Minors).
