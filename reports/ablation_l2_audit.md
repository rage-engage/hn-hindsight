# L2 ablation: who was right when full context said "faded"?

"What was never fixed?" was supposed to be our strongest long-context case: calling an issue *faded*, rather than still open, means knowing it stopped coming up, and retrieval can't prove an absence. So we checked every case where full context (C) said `faded` and retrieval (B2, handed C's issue list) said the issue was still open, recurring or fixed. For each one, we read the later comments B2 cited and asked whether they raise the same issue.

**Auditor:** Claude Code (Opus 5.5). Not blind: we knew which arm said what. Gio hasn't reviewed it yet.

| Who was right | n |
|---|---:|
| retrieval (B2) | 8 |
| full context (C) | 6 |
| neither | 1 |
| can't tell | 4 |

**Retrieval was right 8 times; full context was right 6 times.** In the 8 cases, full context called an issue faded even though HN was still raising it in later comments, mostly in 2023–2026, so it missed late mentions somewhere in 0.7–1M tokens. In one of them, Caddy's licensing, retrieval found the comment saying it had been *fixed*. Retrieval's 6 errors all have the same cause: it treats a comment that's merely similar to the issue as a mention of it.

So on this check, long context didn't give the better answer to "has it stopped?". Full context has better precision, and retrieval targeted per issue has better recall of late mentions.

| # | Subject | Issue | C | B2 | Right | Note |
|---:|---|---|---|---|---|---|
| 1 | cloud-hosting-costs | hetzner-network-quality: Hetzner network described as lossy, congested or unreliable at times. | faded (2011-10..2021-09) | still_open (2011-10..2026-04) | retrieval (B2) | A 2026 comment says Hetzner has been very unstable lately. Same issue, still raised. |
| 2 | cloud-hosting-costs | ipv6-support-gaps: Major hosting and platform providers still lack complete IPv6 support. | faded (2014-05..2024-02) | still_open (2013-05..2026-04) | retrieval (B2) | 2025 and 2026 comments: still no IPv6 on GitHub and in Docker. Same issue, still raised. |
| 3 | vcs-migrations | git-master-main-rename-pain: Default branch rename from master to main caused confusion. | faded (2020-06..2025-11) | fixed (2020-06..2025-11) | neither | C says faded with last seen 2025-11, which is still_open by its own rule. B's "fix" (Git 3.0 defaults to main) doesn't fix the confusion. |
| 4 | web-servers | apache-config-complexity: Apache configuration and documentation are verbose and hard to reason about. | faded (2010-12..2022-10) | still_open (2008-11..2026-10) | full context (C) | B's late comments criticize Apache in general and explain a RewriteCond bug, not config complexity. Similar topic, different issue. |
| 5 | web-servers | apache-protocol-lag: Apache trails on HTTP/2 and HTTP/3 support. | faded (2012-04..2023-10) | recurring (2014-11..2023-10) | can't tell | No evidence later than C's. faded vs recurring turns on gaps we didn't check. |
| 6 | web-servers | nginx-htaccess-compat: Nginx has no .htaccess-style per-directory configuration. | faded (2011-11..2023-05) | recurring (2010-11..2025-07) | full context (C) | B's 2025 comment praises Apache's www-root model; it isn't about nginx lacking .htaccess. |
| 7 | web-servers | nginx-module-recompile: Adding modules to nginx requires rebuilding the whole server. | faded (2010-02..2019-03) | still_open (2010-02..2026-05) | full context (C) | B's comments are about compiling nginx in general, not rebuilding it to add a module. |
| 8 | web-servers | webserver-app-deploy: Wiring an app server behind nginx/WSGI/gunicorn remains a deployment nightmare. | faded (2012-10..2020-10) | still_open (2010-10..2025-12) | retrieval (B2) | Dec 2025: "The worst part of a setup like this is deployment" (nginx in front of app servers). Same issue. |
| 9 | web-servers | nginx-oss-features-paywalled: Health checks, metrics and cache purge are only in paid NGINX Plus. | faded (2015-12..2022-12) | recurring (2014-03..2022-12) | can't tell | Both end 2022-12. faded vs recurring turns on gaps we didn't check. |
| 10 | web-servers | apache-slow-process-model: Apache's process/thread model is slow and its event MPM limited. | faded (2011-03..2017-04) | recurring (2008-07..2025-07) | full context (C) | B's late comment is the www-root one again, not about Apache being slow. |
| 11 | web-servers | apache-prefork-memory: Apache prefork with mod_php blows up memory under load. | faded (2010-06..2013-09) | recurring (2010-07..2025-11) | retrieval (B2) | 2024: "You shouldn't use mod_php", citing Apache's own memory-leak advice. 2025: capping Apache workers for WordPress. The issue came back. |
| 12 | web-servers | caddy-v2-config-break: Caddy v2 broke v1 configurations and workflows. | faded (2020-09..2023-08) | recurring (2020-09..2024-05) | retrieval (B2) | 2024 comments on Caddy config breaking and being a nightmare after the config change. C missed them; neither arm calls it open. |
| 13 | web-servers | caddy-commercial-license: Confusing commercial licensing and pricing around Caddy. | faded (2017-04..2019-10) | fixed (2016-03..2022-06) | retrieval (B2) | B found the fix: a 2022 comment glad Caddy went back to open source. C called it faded with no fix. |
| 14 | web-servers | nginx-cgi-fpm: Nginx plus FastCGI/PHP-FPM is complicated compared with mod_php. | faded (2009-03..2011-05) | still_open (2009-03..2026-10) | full context (C) | A 2023 PHP-FPM complaint is real, but B's 2026 'still open' rests on an unrelated comment. C's faded holds; its last-seen 2011 is too early. |
| 15 | single-board-computers | arm-cross-compile-toolchain: Cross-compiling for ARM boards is painful to set up and maintain. | faded (2014-03..2025-01) | recurring (2014-03..2025-07) | can't tell | B's 2025-07 comment rebuts a complaint. Neither date is within the last 12 months, so neither status is open. |
| 16 | single-board-computers | rpi-gpio-adc-pwm-limits: Few PWM/ADC pins and awkward GPIO access limit real-time I/O. | faded (2014-04..2024-07) | still_open (2015-08..2025-12) | full context (C) | B's Dec 2025 comment is about N100 prices and SBC power, not GPIO/ADC/PWM. |
| 17 | single-board-computers | arduino-header-spacing: Shield headers use awkward non-standard spacing and pin mapping. | faded (2012-05..2020-05) | recurring (2012-09..2025-10) | retrieval (B2) | Oct 2025: Arduino's pin mapping "another annoying footgun". Same issue; C's last-seen 2020 missed it. |
| 18 | single-board-computers | rpi-open-phone-wish: Wish for a genuinely open, pocketable phone built from Pi-class hardware. | faded (2019-03..2025-10) | recurring (2014-10..2025-10) | can't tell | No evidence later than C's. faded vs recurring turns on gaps we didn't check. |
| 19 | single-board-computers | arduino-price-vs-clones: Official Arduino boards are overpriced relative to capable clones. | faded (2015-04..2021-07) | recurring (2015-12..2025-10) | retrieval (B2) | 2023 and 2025 comments on buying cheap Arduino-compatible boards over official ones. The issue continued. |
