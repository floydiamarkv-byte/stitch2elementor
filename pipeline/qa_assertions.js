#!/usr/bin/env node
/**
 * qa_assertions.js — stitch2elementor v32 · E5/S3 QA visual & Único Certificador (R22 / #vetado)
 *
 * Conecta con el runner Playwright remoto CT114 (ws://192.168.1.238:3000/playwright),
 * ejecuta autoScroll COMPLETO + decodificación de imágenes, captura fullPage en
 * 375x812 (mobile) y 1440x900 (desktop), calcula SHA-256 de cada PNG y evalúa las
 * aserciones obligatorias de la Regla del Único Certificador (#vetado L3/L4/L5/L8/L9/L10):
 *   - horizontalOverflow
 *   - imagesLoaded (naturalWidth > 0)
 *   - hamburgerMobile (nav oculto en <=768px exige botón hamburguesa visible)
 *   - contrastFallback (fondos Tailwind con respaldo sólido no transparente)
 *   - logoSize (logo header <= 45px, ideal <= 40px)
 *   - chromePresent (header, footer y nav presentes; omitible con --no-chrome en fragmentos)
 *   - noGiantSVG (viewBox <= 500.000 px²)
 *
 * Uso:   node pipeline/qa_assertions.js <URL> [outPrefix] [--marker <alt_str>] [--no-chrome]
 * Env:   S2E_PLAYWRIGHT_WS (canónico: ws://192.168.1.238:3000/playwright)
 * Exit:  0 PASS mecánico (requiere inspección visual R22) · 1 FAIL · 2 error runner · 3 mal uso
 */

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const rawArgs = process.argv.slice(2);
if (rawArgs.includes('-h') || rawArgs.includes('--help')) {
  console.log('uso: node pipeline/qa_assertions.js <URL> [outPrefix] [--marker <str>] [--no-chrome]');
  process.exit(0);
}

let marker = '';
const noChrome = rawArgs.includes('--no-chrome');
const positional = [];
for (let i = 0; i < rawArgs.length; i++) {
  if (rawArgs[i] === '--marker' && rawArgs[i + 1]) {
    marker = rawArgs[++i];
  } else if (rawArgs[i] === '--no-chrome') {
    continue;
  } else if (!rawArgs[i].startsWith('--')) {
    positional.push(rawArgs[i]);
  }
}

const url = positional[0];
const outPrefix = positional[1] || 'qa';
if (!url) {
  console.error('uso: node pipeline/qa_assertions.js <URL> [outPrefix] [--marker <str>] [--no-chrome]');
  process.exit(3);
}

const ws = process.env.S2E_PLAYWRIGHT_WS || process.env.PLAYWRIGHT_WS_ENDPOINT;
if (!ws) {
  console.error('ERROR: define S2E_PLAYWRIGHT_WS (ej. ws://192.168.1.238:3000/playwright)');
  process.exit(2);
}

function loadChromium() {
  const names = ['playwright', 'playwright-core'];
  for (const n of names) {
    try { return require(n).chromium; } catch (_) {}
  }
  const relCandidates = [
    'SCRIPTS/playwright-runner/node_modules/playwright-core',
    'FLOYDIA/SUBTOOLS/STITCH2ELEMENTOR/repo/node_modules/playwright',
    'node_modules/playwright',
    'node_modules/playwright-core',
  ];
  let cur = __dirname;
  while (true) {
    for (const rel of relCandidates) {
      const p = path.join(cur, rel);
      if (fs.existsSync(p)) {
        try { return require(p).chromium; } catch (_) {}
      }
    }
    const parent = path.dirname(cur);
    if (parent === cur) break;
    cur = parent;
  }
  console.error('ERROR: no se pudo cargar playwright/playwright-core. Define NODE_PATH.');
  process.exit(2);
}

function sha256File(filePath) {
  const buf = fs.readFileSync(filePath);
  return crypto.createHash('sha256').update(buf).digest('hex');
}

const chromium = loadChromium();
const LOGO_MAX_HEIGHT = 45;

(async () => {
  const qaTimeout = parseInt(process.env.S2E_QA_TIMEOUT || '60000', 10);
  const browser = await chromium.connect(ws);
  const results = [];
  const screenshots = {};
  let markerCheck = null;

  const outDir = path.dirname(path.resolve(`${outPrefix}-desktop.png`));
  if (!fs.existsSync(outDir)) {
    fs.mkdirSync(outDir, { recursive: true });
  }

  for (const vp of [
    { width: 375, height: 812, name: 'mobile' },
    { width: 1440, height: 900, name: 'desktop' },
  ]) {
    const context = await browser.newContext({
      viewport: { width: vp.width, height: vp.height },
      ignoreHTTPSErrors: true,
      extraHTTPHeaders: {
        'Cache-Control': 'no-cache, no-store, must-revalidate',
        'Pragma': 'no-cache',
      },
    });
    const page = await context.newPage();
    await page.goto(url, { waitUntil: 'networkidle', timeout: qaTimeout });

    if (marker && markerCheck === null) {
      const html = await page.content();
      markerCheck = { marker, found: html.includes(marker) };
    }

    // AutoScroll obligatorio (R22) + decodificación de imágenes lazy
    await page.evaluate(async () => {
      await new Promise((resolve) => {
        let y = 0;
        const step = () => {
          y += Math.max(300, window.innerHeight * 0.8);
          window.scrollTo(0, y);
          if (y < document.body.scrollHeight) { setTimeout(step, 100); }
          else { window.scrollTo(0, 0); resolve(); }
        };
        step();
      });
      const imgs = Array.from(document.images);
      await Promise.all(imgs.map((img) => {
        img.loading = 'eager';
        if (img.decode) return img.decode().catch(() => {});
        if (img.complete && img.naturalWidth > 0) return Promise.resolve();
        return new Promise((res) => {
          img.addEventListener('load', res, { once: true });
          img.addEventListener('error', res, { once: true });
          setTimeout(res, 2500);
        });
      }));
      window.scrollTo(0, 0);
    });
    await page.waitForLoadState('networkidle').catch(() => {});

    const evalRes = await page.evaluate(({ vpWidth, logoMaxH, skipChrome }) => {
      const isMobile = vpWidth <= 430;
      const scrollW = document.documentElement.scrollWidth;
      const innerW = window.innerWidth;
      const overflowX = scrollW > innerW;

      const imgs = Array.from(document.images).map((i) => ({
        src: i.currentSrc || i.getAttribute('src') || '',
        ok: !i.getAttribute('src') || (i.complete && i.naturalWidth > 0),
      }));
      const brokenImages = imgs.filter((i) => i.src && !i.ok).map((i) => i.src);

      // Contrast fallback (#vetado L10)
      const contrastFailures = [];
      document.querySelectorAll('[class*="bg-"]').forEach((node, idx) => {
        const bg = window.getComputedStyle(node).backgroundColor;
        if (bg === 'rgba(0, 0, 0, 0)' || bg === 'transparent') {
          const cn = String(node.className || '');
          if (cn.includes('bg-[') || cn.includes('bg-slate') || cn.includes('bg-gray')) {
            contrastFailures.push(`bg transparente en '${cn.slice(0, 40)}'`);
          }
        }
      });

      // Logo size (#vetado L3: logo del header <= 45px, excluyendo banners del main/footer)
      const oversizedLogos = [];
      const headerRoots = Array.from(document.querySelectorAll('header, [data-elementor-type="header"], .site-header'));
      headerRoots.forEach((hdr) => {
        hdr.querySelectorAll('img').forEach((img) => {
          const cs = window.getComputedStyle(img);
          if (cs.display === 'none' || cs.visibility === 'hidden') return;
          const r = img.getBoundingClientRect();
          if (r.width === 0 || r.height === 0) return;
          const hint = `${img.className || ''} ${img.alt || ''} ${img.currentSrc || ''}`.toLowerCase();
          const isHeaderLogo = hint.includes('logo') || img.closest('.brand, .site-branding, .elementor-widget-theme-site-logo');
          if (isHeaderLogo && r.height > logoMaxH) {
            oversizedLogos.push({ src: (img.currentSrc || '').slice(0, 80), height: Math.round(r.height) });
          }
        });
      });

      // Giant SVG (#vetado L3 / E8: lienzos de Illustrator sin restricción dimensional, excluyendo iconos e-font-icon-svg)
      const giantSvgs = [];
      document.querySelectorAll('svg').forEach((svg, idx) => {
        if (svg.classList && svg.classList.contains('e-font-icon-svg')) return;
        const vb = svg.getAttribute('viewBox');
        if (vb) {
          const p = vb.trim().split(/\s+/).map(Number);
          const r = svg.getBoundingClientRect();
          if (p.length === 4 && p[2] * p[3] > 500000 && (r.width > 240 || r.height > 240)) {
            giantSvgs.push(`svg[${idx}] viewBox=${p[2]}x${p[3]} rendered=${Math.round(r.width)}x${Math.round(r.height)}`);
          }
        }
      });

      // Chrome present (#vetado L4)
      const hasHeader = !!document.querySelector('header, [class*="header" i], [id*="header" i]');
      const hasFooter = !!document.querySelector('footer, [class*="footer" i], [id*="footer" i]');
      const hasNav = !!document.querySelector('nav, [class*="menu" i], [id*="menu" i]');
      const chromeOk = skipChrome ? true : (hasHeader && hasFooter);

      // Hamburger mobile (#vetado L8)
      let hamburgerOk = true;
      if (isMobile && hasNav) {
        const navs = Array.from(document.querySelectorAll('nav'));
        const navHidden = navs.length > 0 && navs.every((n) => {
          const cs = window.getComputedStyle(n);
          return cs.display === 'none' || cs.visibility === 'hidden';
        });
        if (navHidden) {
          const btns = Array.from(document.querySelectorAll('button, a[role="button"], [class*="hamburger" i], [class*="burger" i], [class*="menu-toggle" i]'));
          hamburgerOk = btns.some((b) => {
            const cs = window.getComputedStyle(b);
            if (cs.display === 'none' || cs.visibility === 'hidden') return false;
            const t = `${b.className || ''} ${b.id || ''} ${b.getAttribute('aria-label') || ''} ${b.textContent || ''}`.toLowerCase();
            return /hamb|burger|menu|toggle|☰/.test(t);
          });
        }
      }

      return {
        scrollWidth: scrollW,
        innerWidth: innerW,
        overflowX,
        images: imgs.length,
        brokenImages,
        assertions: {
          horizontalOverflow: { pass: !overflowX, scrollWidth: scrollW, innerWidth: innerW },
          imagesLoaded: { pass: brokenImages.length === 0, total: imgs.length, broken: brokenImages },
          hamburgerMobile: { pass: hamburgerOk },
          contrastFallback: { pass: contrastFailures.length === 0, issues: contrastFailures },
          logoSize: { pass: oversizedLogos.length === 0, maxAllowedPx: logoMaxH, oversized: oversizedLogos },
          chromePresent: { pass: chromeOk, header: hasHeader, footer: hasFooter, nav: hasNav },
          noGiantSVG: { pass: giantSvgs.length === 0, issues: giantSvgs },
        },
      };
    }, { vpWidth: vp.width, logoMaxH: LOGO_MAX_HEIGHT, skipChrome: noChrome });

    const shotPath = path.resolve(`${outPrefix}-${vp.name}.png`);
    await page.screenshot({ path: shotPath, fullPage: true });
    const shotSha = sha256File(shotPath);
    screenshots[vp.name] = { path: shotPath, sha256: shotSha };

    results.push({
      viewport: vp.name,
      width: vp.width,
      height: vp.height,
      screenshot: shotPath,
      sha256: shotSha,
      overflowX: evalRes.overflowX,
      images: evalRes.images,
      brokenImages: evalRes.brokenImages,
      assertions: evalRes.assertions,
    });
    await context.close();
  }

  await browser.close();

  const summaryAssertions = {
    horizontalOverflow: results.every((r) => r.assertions.horizontalOverflow.pass),
    imagesLoaded: results.every((r) => r.assertions.imagesLoaded.pass),
    hamburgerMobile: results.every((r) => r.assertions.hamburgerMobile.pass),
    contrastFallback: results.every((r) => r.assertions.contrastFallback.pass),
    logoSize: results.every((r) => r.assertions.logoSize.pass),
    chromePresent: results.every((r) => r.assertions.chromePresent.pass),
    noGiantSVG: results.every((r) => r.assertions.noGiantSVG.pass),
  };
  if (markerCheck !== null) {
    summaryAssertions.deployMarker = markerCheck.found;
  }

  const allPass = Object.values(summaryAssertions).every(Boolean);
  const payload = {
    url,
    runner: ws,
    pass: allPass,
    verdict: allPass ? 'PASS' : 'FAIL',
    assertions: Object.fromEntries(
      Object.entries(summaryAssertions).map(([k, v]) => [k, { pass: v }])
    ),
    screenshots,
    results,
  };
  console.log(JSON.stringify(payload, null, 2));
  console.error(allPass
    ? '✅ QA mecánico PASS (Único Certificador: PNG + SHA-256 + aserciones) — inspeccionar capturas (R22)'
    : '❌ QA FAIL: una o más aserciones fallaron — revisar JSON y capturas');
  process.exit(allPass ? 0 : 1);
})().catch((e) => {
  console.error('ERROR QA:', e.message);
  process.exit(2);
});
