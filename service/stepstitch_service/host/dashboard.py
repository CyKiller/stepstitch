"""Operator console for the StepStitch ingest host.

A single self-contained HTML page (no external assets, no build step) served at
``GET /dashboard`` under ``default-src 'none'`` with a per-request script nonce. It calls only
the **read-only / draft** operator endpoints with the admin bearer token the operator pastes in
(kept in sessionStorage, never persisted). It can preview drafts and run a **dry-run** deliver,
but exposes no destructive action.

Typography ships inside the page: ``__FONT_SANS_B64__`` is substituted with the base64 woff2
from :mod:`server.fonts` at render time. That is why the CSP carries ``font-src data:`` — the
bytes are already in the document and the directive grants no network reach. A system font stack
is the single clearest tell that an interface is an internal tool rather than a product.

Organised around the **failure shape**, not the trace: traces that broke the same way collapse
into one card on a pipeline board whose columns are derived from the verdict state machine in
``stepstitch_service.verification.verdict``. Forty reports of one bug is one decision.

All markup is built through ``el()``, which escapes by construction — there is no string
concatenation into ``innerHTML`` anywhere in this file, which is what the XSS-guard tests in
``server/tests/test_host.py`` exist to keep true.
"""

DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%2308090a'/%3E%3Cg fill='%2334d399'%3E%3Ccircle cx='10' cy='10' r='3'/%3E%3Crect x='16' y='7' width='6' height='6' rx='1.5'/%3E%3Cpath d='M10 18l3 6H7z'/%3E%3Crect x='16' y='19' width='7' height='4' rx='2'/%3E%3C/g%3E%3C/svg%3E">
<title>StepStitch - operator console</title>
<style>
  /* Geist Variable, embedded as a data: URI — the console cannot fetch a font under
     `default-src 'none'`, and a system stack is the clearest tell that something is an internal
     tool rather than a product. One variable file covers every weight. See server/fonts.py. */
  @font-face {
    font-family: "GeistConsole";
    src: url("data:font/woff2;base64,__FONT_SANS_B64__") format("woff2");
    font-weight: 100 900;
    font-style: normal;
    font-display: block;
  }

  :root {
    /* Near-black with a hint of blue, layered rather than flat. Borders are alpha so they sit
       ON the surface instead of fighting it. Every colour the page uses is a token here, and
       the light theme below redefines them: a hard-coded white-alpha hover or green would
       vanish on a light background. Each text token meets 4.5:1 on every background token
       (server/tests/test_dashboard_contrast.py). */
    color-scheme:dark;
    --bg:#08090a;
    --panel:#0c0d0f;
    --surface:#101114;
    --raised:#16171b;
    --line:rgba(255,255,255,.07);
    --line-strong:rgba(255,255,255,.12);
    /* Washes for hover, selection and quiet fills, weakest first. */
    --tint-1:rgba(255,255,255,.025);
    --tint-2:rgba(255,255,255,.05);
    --tint-3:rgba(255,255,255,.08);
    --tint-4:rgba(255,255,255,.14);
    --fg:#eceef1;
    --muted:#8a8f98;
    --faint:#7e838c;
    --code:#c9ccd1;
    --accent:#34d399;
    --accent-2:#2dd4bf;
    --accent-solid:#34d399;
    --accent-hover:#4ade9f;
    --accent-fg:#04241a;
    --accent-dim:rgba(52,211,153,.13);
    --ok:#34d399; --bad:#f87171; --warn:#fbbf24; --info:#7aa2f7;
    --shadow:rgba(0,0,0,.9);
    --card-shadow:none;
    --s-untriaged:#5c616a; --s-known_shape:#34d399; --s-repro_invalid:#fbbf24;
    --s-reproduced:#7aa2f7; --s-fix_failed:#f87171; --s-fixed:#34d399;
    --r:6px; --r-lg:9px;
    --ease:cubic-bezier(.32,.72,0,1);
    --sidebar:244px;
  }
  /* The light theme: the same tokens as web/ (zinc neutrals, emerald-700 accent). It follows
     the system setting; there is no separate switch to forget. */
  @media (prefers-color-scheme: light) {
    :root {
      color-scheme:light;
      --bg:#fafafa;
      --panel:#f4f4f5;
      --surface:#ffffff;
      --raised:#ffffff;
      --line:rgba(24,24,27,.1);
      --line-strong:rgba(24,24,27,.17);
      --tint-1:rgba(24,24,27,.025);
      --tint-2:rgba(24,24,27,.045);
      --tint-3:rgba(24,24,27,.07);
      --tint-4:rgba(24,24,27,.13);
      --fg:#18181b;
      --muted:#52525b;
      --faint:#67676f;
      --code:#27272a;
      --accent:#047857;
      --accent-2:#0d9488;
      --accent-solid:#047857;
      --accent-hover:#065f46;
      --accent-fg:#ffffff;
      --accent-dim:rgba(4,120,87,.06);
      /* Status text sits on its own 8% tint in pills; these stay at 4.5:1 or better there. */
      --ok:#036b4c; --bad:#b91c1c; --warn:#92400e; --info:#1d4ed8;
      --shadow:rgba(24,24,27,.22);
      /* White cards on a near-white page need a hairline of depth to read as cards. */
      --card-shadow:0 1px 2px rgba(24,24,27,.05), 0 6px 18px -12px rgba(24,24,27,.14);
      --s-untriaged:#71717a; --s-known_shape:#059669; --s-repro_invalid:#d97706;
      --s-reproduced:#2563eb; --s-fix_failed:#dc2626; --s-fixed:#059669;
    }
  }
  * { box-sizing:border-box; }
  [hidden] { display:none !important; }
  html, body { height:100%; }
  body {
    margin:0; background:var(--bg); color:var(--fg);
    font:400 13px/1.5 "GeistConsole", ui-sans-serif, system-ui, -apple-system, sans-serif;
    letter-spacing:-.01em;
    -webkit-font-smoothing:antialiased; -moz-osx-font-smoothing:grayscale;
    display:flex; overflow:hidden;
  }
  .mono, code, pre { font-family:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace; letter-spacing:0; }
  ::selection { background:color-mix(in srgb, var(--accent) 26%, transparent); }
  :focus-visible { outline:2px solid var(--accent); outline-offset:1px; border-radius:var(--r); }
  ::-webkit-scrollbar { width:9px; height:9px; }
  ::-webkit-scrollbar-thumb { background:var(--tint-3); border-radius:9px; }
  ::-webkit-scrollbar-thumb:hover { background:var(--tint-4); }
  ::-webkit-scrollbar-track { background:transparent; }

  .grain {
    position:fixed; inset:0; z-index:60; pointer-events:none; opacity:.022; mix-blend-mode:overlay;
    background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
  }

  /* ---- sidebar ---- */
  aside.sidebar {
    width:var(--sidebar); flex:0 0 var(--sidebar); height:100vh;
    background:var(--panel); border-right:1px solid var(--line);
    display:flex; flex-direction:column; padding:12px 10px 10px;
  }
  .brandrow { display:flex; align-items:center; gap:8px; padding:4px 8px 14px; }
  .mark {
    width:20px; height:20px; border-radius:5px; flex:0 0 auto;
    background:linear-gradient(150deg, var(--accent), var(--accent-2));
    box-shadow:0 0 0 1px color-mix(in srgb, var(--accent) 25%, transparent), 0 4px 14px -6px color-mix(in srgb, var(--accent) 60%, transparent);
  }
  .brandrow b { font-size:13.5px; font-weight:600; letter-spacing:-.02em; }
  .brandrow .env { font-size:10.5px; color:var(--faint); margin-left:auto; }

  .sgroup { margin-bottom:2px; }
  .slabel {
    font-size:10.5px; font-weight:550; letter-spacing:.06em; text-transform:uppercase;
    color:var(--faint); padding:12px 8px 5px;
  }
  .snav { display:flex; align-items:center; gap:9px; width:100%;
    padding:6px 8px; border:none; background:none; color:var(--muted);
    font:inherit; font-size:13px; border-radius:var(--r); cursor:pointer; text-align:left;
    transition:background-color .12s var(--ease), color .12s var(--ease); }
  .snav:hover { background:var(--tint-2); color:var(--fg); }
  .snav[aria-current="page"], .snav[aria-pressed="true"] { background:var(--tint-3); color:var(--fg); font-weight:500; }
  .snav .dot { width:7px; height:7px; border-radius:2px; flex:0 0 auto; background:var(--faint); }
  .snav .ct { margin-left:auto; font-size:11.5px; color:var(--faint); font-variant-numeric:tabular-nums; }
  .snav.on .ct { color:var(--muted); }
  /* Sidebar dots reuse the stage tokens defined with the overview, so the donut, the legend
     and the nav can never disagree about what colour a stage is. */
  .d-untriaged { background:var(--s-untriaged) !important; }
  .d-known_shape { background:var(--s-known_shape) !important; }
  .d-repro_invalid { background:var(--s-repro_invalid) !important; }
  .d-reproduced { background:var(--s-reproduced) !important; }
  .d-fix_failed { background:var(--s-fix_failed) !important; }
  .d-fixed { background:var(--s-fixed) !important; }

  /* A stepped list, not a wrapped sentence: at 244px the inline arrows stranded themselves on
     their own lines and the whole legend read as broken. */
  .legend { margin:0; padding:0 8px; font-size:11px; line-height:1.5; color:var(--faint);
    counter-reset:fl; }
  .legend i { display:block; font-style:normal; padding:2px 0 2px 16px; position:relative;
    counter-increment:fl; }
  .legend i::before { content:counter(fl); position:absolute; left:0; top:2px;
    color:color-mix(in srgb, var(--accent) 70%, transparent); font-variant-numeric:tabular-nums; font-size:10px; }

  .sfoot { margin-top:auto; padding:10px 8px 2px; border-top:1px solid var(--line); }
  .privacy { font-size:10.5px; line-height:1.65; color:var(--faint); }
  .privacy strong { display:block; color:var(--muted); font-weight:550; margin-bottom:3px; }
  .privacy .never { text-decoration:line-through; text-decoration-color:color-mix(in srgb, var(--bad) 50%, transparent); }
  .guarantees { font-size:10px; line-height:1.6; color:var(--faint); margin-top:9px; }

  /* ---- main ---- */
  main.view { flex:1 1 auto; min-width:0; height:100vh; display:flex; flex-direction:column; }
  .topbar {
    height:45px; flex:0 0 auto; display:flex; align-items:center; gap:10px;
    padding:0 16px; border-bottom:1px solid var(--line); background:var(--bg);
  }
  /* The topbar is a fixed 45px row, so a long failure headline must truncate rather than
     wrap — wrapping pushed the breadcrumb over the toggle and status text on narrow screens. */
  .crumbs { font-size:13px; color:var(--fg); font-weight:500; display:flex; align-items:center; gap:7px; min-width:0; flex-wrap:nowrap; overflow:hidden; }
  .crumbs > * { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .crumbs .sep { color:var(--faint); }
  .crumbs button { background:none; border:none; color:var(--muted); font:inherit; padding:0; cursor:pointer; }
  .crumbs button:hover { color:var(--fg); }
  .spacer { flex:1; }
  .kbd {
    display:inline-flex; align-items:center; gap:3px; padding:2px 5px; border-radius:4px;
    border:1px solid var(--line); background:var(--tint-1);
    font-size:10.5px; color:var(--faint); font-family:inherit;
  }
  .searchbtn {
    display:flex; align-items:center; gap:8px; height:27px; padding:0 8px 0 9px;
    border:1px solid var(--line); background:var(--tint-1); color:var(--faint);
    border-radius:var(--r); font:inherit; font-size:12.5px; cursor:pointer; min-width:190px;
    transition:border-color .15s var(--ease), background-color .15s var(--ease);
  }
  .searchbtn:hover { border-color:var(--line-strong); background:var(--tint-2); }
  .searchbtn .kbd { margin-left:auto; }
  input#search { position:absolute; width:1px; height:1px; opacity:0; pointer-events:none; }

  .switch { display:inline-flex; align-items:center; gap:7px; font-size:12px; color:var(--muted); cursor:pointer; white-space:nowrap; }
  .switch input { appearance:none; width:28px; height:16px; border-radius:999px; background:var(--tint-3); border:1px solid var(--line); position:relative; cursor:pointer; transition:background-color .18s var(--ease); }
  .switch input::after { content:""; position:absolute; top:1.5px; left:1.5px; width:11px; height:11px; border-radius:50%; background:var(--faint); transition:transform .18s var(--ease), background-color .18s var(--ease); }
  .switch input:checked { background:var(--accent-dim); border-color:color-mix(in srgb, var(--accent) 40%, transparent); }
  .switch input:checked::after { transform:translateX(12px); background:var(--accent); }
  .switch:hover { color:var(--fg); }
  .status { font-size:11.5px; color:var(--faint); white-space:nowrap; }
  .status b { color:var(--muted); font-weight:500; }

  .content { flex:1 1 auto; overflow:auto; min-height:0; }

  /* ---- overview ---- */
  /* Stage colours are tokens (in :root, above) so the donut, the legend and the sidebar
     dots can never drift. */
  .ov{padding:0 30px 64px;max-width:1340px;margin:0 auto}
  .ov .hero{display:grid;grid-template-columns:1.05fr .95fr;gap:40px;align-items:center;
    padding:46px 0 38px}
  .ov .eyebrow{font-size:10.5px;letter-spacing:.19em;text-transform:uppercase;
    color:var(--accent);margin:0 0 14px}
  .ov h1{margin:0;font-size:clamp(34px,4.1vw,56px);font-weight:600;letter-spacing:-.045em;
    line-height:1.03}
  .ov h1 b{color:var(--accent);font-weight:600}
  .ov .lede{color:var(--muted);font-size:14.5px;margin:16px 0 0;max-width:47ch;line-height:1.65}
  .ov .cta{display:flex;gap:9px;margin-top:24px}
  .ov .cta button{border-radius:99px;padding:8px 16px;font-size:13px}

  /* Every open failure as its own mark — the glyph stops being decoration. */
  .cst{position:relative;height:320px}
  .cnode{position:absolute;padding:9px;border-radius:12px;border:1px solid var(--line);
    background:color-mix(in srgb, var(--raised) 72%, transparent);cursor:pointer;
    box-shadow:0 12px 34px -18px var(--shadow);
    transition:transform .3s var(--ease),border-color .3s var(--ease)}
  .cnode:hover{transform:translateY(-3px);border-color:color-mix(in srgb, var(--accent) 50%, transparent)}
  .cnode.lead{padding:16px;border-color:color-mix(in srgb, var(--accent) 34%, transparent);
    box-shadow:0 0 0 1px color-mix(in srgb, var(--accent) 12%, transparent),0 22px 60px -26px color-mix(in srgb, var(--accent) 50%, transparent)}
  .cnode .cl{display:block;font-size:9.5px;color:var(--faint);margin-top:5px;text-align:center}

  .stripe{display:grid;grid-template-columns:repeat(4,1fr);
    border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
  .stripe .st{padding:20px 24px 18px;border-left:1px solid var(--line)}
  .stripe .st:first-child{border-left:none;padding-left:0}
  .stripe .k{font-size:11.5px;color:var(--faint)}
  .stripe .v{font-size:34px;font-weight:600;letter-spacing:-.042em;margin-top:5px;line-height:1;
    font-variant-numeric:tabular-nums}
  .stripe .d{font-size:11.5px;color:var(--faint);margin-top:6px}

  .ov .two{display:grid;grid-template-columns:1.5fr 1fr;gap:18px;margin-top:30px}
  .ov .card{background:var(--surface);border:1px solid var(--line);border-radius:16px;
    padding:22px 24px}
  .ov .card.accent{border-color:color-mix(in srgb, var(--accent) 16%, transparent);
    background:linear-gradient(158deg,color-mix(in srgb, var(--accent) 7.5%, transparent),var(--surface) 52%)}
  .ov .ch{display:flex;align-items:baseline;gap:11px;margin-bottom:18px}
  .ov .ch h2{margin:0;font-size:14.5px;font-weight:550;letter-spacing:-.022em}
  .ov .ch .sub{font-size:12px;color:var(--faint)}
  .ov .ch .rt{margin-left:auto;font-size:12px;color:var(--accent)}
  .ov .axis{display:flex;justify-content:space-between;font-size:10.5px;color:var(--faint);
    margin-top:9px}
  .chart{display:block}

  .ringwrap{display:flex;align-items:center;position:relative}
  .ringmid{position:absolute;left:66px;top:50%;transform:translate(-50%,-50%);text-align:center}
  .ringmid .b{font-size:25px;font-weight:600;letter-spacing:-.03em;line-height:1;
    font-variant-numeric:tabular-nums}
  .ringmid .s{font-size:10px;color:var(--faint);margin-top:2px}
  .legend{display:flex;flex-direction:column;gap:9px;margin-left:20px;flex:1}
  .lg{display:flex;align-items:center;gap:9px;font-size:12.5px}
  .lg .sw{width:8px;height:8px;border-radius:3px;flex:0 0 auto}
  .lg .n{margin-left:auto;color:var(--muted);font-weight:550;font-variant-numeric:tabular-nums}

  .prow{display:flex;align-items:center;gap:13px;padding:10px 0;border-top:1px solid var(--line)}
  .prow:first-child{border-top:none;padding-top:0}
  .prow .nm{font-size:12.5px;min-width:92px}
  .prow .bar{flex:1;height:7px;border-radius:99px;background:var(--tint-2);
    overflow:hidden}
  .prow .fill{display:block;height:100%;border-radius:99px;
    background:linear-gradient(90deg,var(--accent-2),var(--accent))}
  .prow .n{font-size:12px;color:var(--muted);min-width:74px;text-align:right;
    font-variant-numeric:tabular-nums}

  .orow{display:flex;align-items:center;gap:11px;width:100%;text-align:left;padding:9px 0;
    background:none;border:none;border-top:1px solid var(--line);color:var(--fg);font:inherit;
    cursor:pointer}
  .orow:first-child{border-top:none}
  .orow:hover{background:var(--tint-1)}
  .orow .t{flex:1;font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .orow .pp{font-size:11.5px;color:var(--muted);min-width:62px;text-align:right}
  .orow .wh{font-size:11.5px;color:var(--faint);min-width:70px;text-align:right}
  @media(max-width:1120px){.ov .hero,.ov .two{grid-template-columns:1fr}.cst{display:none}}

  /* ---- grouped list (the board, as a list) ---- */
  .ghead {
    position:sticky; top:0; z-index:2; display:flex; align-items:center; gap:9px;
    padding:7px 16px; background:var(--panel); border-bottom:1px solid var(--line);
    font-size:11.5px; color:var(--muted); cursor:pointer; user-select:none;
  }
  .ghead:hover { background:var(--surface); }
  .ghead .gname { font-weight:550; color:var(--fg); letter-spacing:-.005em; }
  .ghead .gct { color:var(--faint); font-variant-numeric:tabular-nums; }
  .ghead .gwhy { color:var(--faint); font-size:11px; }
  .ghead .chev { color:var(--faint); font-size:9px; width:9px; transition:transform .18s var(--ease); }
  .ghead.collapsed .chev { transform:rotate(-90deg); }

  .row {
    display:flex; align-items:center; gap:11px; width:100%; text-align:left;
    padding:0 16px; height:42px; background:none; border:none; border-bottom:1px solid var(--line);
    color:var(--fg); font:inherit; cursor:pointer; position:relative;
    transition:background-color .12s var(--ease);
  }
  .row:hover { background:var(--tint-1); }
  .row.sel { background:var(--tint-2); }
  .row.sel::before { content:""; position:absolute; left:0; top:0; bottom:0; width:2px; background:var(--accent); }
  .row .rt { font-size:13px; font-weight:450; letter-spacing:-.008em; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; flex:1 1 auto; }
  .row .rt.mono { font-size:12.5px; }
  .row .meta { display:flex; align-items:center; gap:14px; flex:0 0 auto; font-size:11.5px; color:var(--faint); font-variant-numeric:tabular-nums; }
  .row .seen { color:var(--accent); font-size:11.5px; white-space:nowrap; }
  .row .cnt { min-width:74px; text-align:right; }
  .row .when { min-width:78px; text-align:right; }

  .listempty { padding:22px 16px; font-size:12.5px; color:var(--faint); }

  /* ---- command palette ---- */
  .scrim { position:fixed; inset:0; z-index:70; background:rgba(4,5,6,.62); backdrop-filter:blur(3px); display:grid; place-items:start center; padding-top:14vh; }
  .palette {
    width:min(560px, 92vw); background:var(--raised); border:1px solid var(--line-strong);
    border-radius:11px; overflow:hidden;
    box-shadow:0 24px 70px -18px var(--shadow), 0 0 0 1px var(--tint-1) inset;
  }
  .palette input {
    width:100%; border:none; background:none; color:var(--fg); font:inherit; font-size:14.5px;
    padding:14px 16px; outline:none; letter-spacing:-.01em;
  }
  .palette input::placeholder { color:var(--faint); }
  .presults { max-height:52vh; overflow:auto; border-top:1px solid var(--line); }
  .pitem {
    display:flex; align-items:center; gap:10px; width:100%; text-align:left;
    padding:9px 16px; border:none; background:none; color:var(--fg); font:inherit; font-size:13px; cursor:pointer;
  }
  .pitem .pk { margin-left:auto; font-size:11px; color:var(--faint); }
  .pitem.on { background:var(--tint-3); }
  .pitem .ps { color:var(--faint); font-size:11.5px; }
  .pempty { padding:16px; color:var(--faint); font-size:12.5px; }

  /* ---- detail ---- */
  .detail { padding:24px 28px 56px; max-width:1080px; }
  .verdict { display:flex; gap:16px; align-items:flex-start; }
  .verdict h1 { margin:0; font-size:21px; font-weight:560; letter-spacing:-.022em; line-height:1.3; text-wrap:pretty; }
  .verdict .facts { display:flex; flex-wrap:wrap; gap:6px 12px; margin-top:8px; font-size:12.5px; color:var(--faint); }
  .next {
    margin-top:18px; padding:11px 13px; border-radius:var(--r-lg);
    border:1px solid color-mix(in srgb, var(--accent) 22%, transparent); background:var(--accent-dim); font-size:13px; line-height:1.55;
  }
  .next .lab { font-size:10.5px; letter-spacing:.07em; text-transform:uppercase; color:var(--accent); margin-bottom:3px; }
  /* The primary act on a failure: get the reproduction out of the browser and into CI. */
  .workflow-stripe { margin-top:14px; padding:12px 14px; border:1px solid var(--line-strong); border-radius:var(--r-lg); background:var(--surface); display:flex; flex-direction:column; gap:6px; }
  .workflow-steps { display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
  .workflow-step { font-size:12px; padding:3px 10px; border-radius:999px; border:1px solid var(--line); color:var(--muted); }
  .workflow-step.done { border-color:var(--ok); color:var(--ok); }
  .workflow-step.current { border-color:var(--accent); color:var(--accent); font-weight:600; }
  .workflow-next { font-size:13.5px; }
  .primary-actions { margin-top:20px; padding:13px 14px 4px; border:1px solid var(--line-strong); border-radius:var(--r-lg); background:var(--surface); }
  .primary-actions .lab { font-size:10.5px; letter-spacing:.07em; text-transform:uppercase; color:var(--muted); margin-bottom:9px; }
  .primary-actions .row-actions { margin-bottom:9px; }
  /* Demo banner: permanent, above everything, impossible to mistake for chrome. */
  .demobar {
    position:sticky; top:0; z-index:60; display:flex; gap:10px; align-items:baseline;
    flex-wrap:wrap; padding:8px 16px; font-size:12.5px; line-height:1.5;
    background:var(--accent-dim); border-bottom:1px solid color-mix(in srgb, var(--accent) 32%, transparent); color:var(--fg);
  }
  .demobar b { color:var(--accent); font-weight:560; flex:0 0 auto; }
  .demobar span { color:var(--muted); }

  .tabs { display:flex; gap:1px; margin:24px 0 0; border-bottom:1px solid var(--line); flex-wrap:wrap; }
  .tabs button {
    background:none; border:none; border-bottom:1.5px solid transparent; border-radius:0;
    color:var(--muted); font:inherit; font-size:12.5px; padding:8px 11px; cursor:pointer;
    transition:color .15s var(--ease), border-color .15s var(--ease);
  }
  .tabs button:hover { color:var(--fg); }
  .tabs button[aria-selected="true"] { color:var(--fg); border-bottom-color:var(--accent); }
  .panel { padding-top:20px; }

  .box { background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg); padding:14px 15px; margin-bottom:11px; }
  .box h3 { margin:0 0 10px; font-size:11px; font-weight:550; color:var(--faint); text-transform:uppercase; letter-spacing:.06em; }
  .grid2 { display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:11px; }
  pre {
    white-space:pre-wrap; word-break:break-word; margin:0;
    background:var(--bg); border:1px solid var(--line); border-radius:var(--r);
    padding:12px; font-size:12px; line-height:1.62; max-height:420px; overflow:auto; color:var(--code);
  }
  table { width:100%; border-collapse:collapse; font-size:12.5px; }
  th { text-align:left; color:var(--faint); font-weight:550; padding:3px 12px 6px 0; }
  td { padding:3px 12px 3px 0; vertical-align:top; }
  td.k { color:var(--faint); white-space:nowrap; }
  ul.tight { margin:6px 0 0; padding-left:17px; font-size:12.5px; color:var(--muted); }
  ul.tight li { margin-bottom:2px; }
  .chips { display:flex; flex-wrap:wrap; gap:5px; margin-top:8px; }
  .chip { border:1px solid var(--line); background:var(--tint-1); border-radius:5px; padding:2px 7px; font-size:11.5px; color:var(--muted); }
  .chip.strike { text-decoration:line-through; text-decoration-color:color-mix(in srgb, var(--bad) 50%, transparent); }
  .note { font-size:11.5px; color:var(--faint); margin-top:8px; line-height:1.6; }
  .row-actions { display:flex; gap:7px; flex-wrap:wrap; margin-bottom:12px; }

  /* ---- controls ---- */
  button, input, select, textarea {
    font:inherit; color:var(--fg); background:var(--surface);
    border:1px solid var(--line); border-radius:var(--r); padding:5px 9px; font-size:12.5px;
  }
  button { cursor:pointer; transition:background-color .14s var(--ease), border-color .14s var(--ease); }
  button:hover { border-color:var(--line-strong); background:var(--raised); }
  button:active { transform:translateY(.5px); }
  button.primary { background:var(--accent-solid); border-color:var(--accent-solid); color:var(--accent-fg); font-weight:550; }
  button.primary:hover { background:var(--accent-hover); border-color:var(--accent-hover); }
  button.ghost { background:none; }
  button.link { background:none; border:none; color:var(--accent); padding:0; font-size:12.5px; }
  button.link:hover { background:none; text-decoration:underline; }
  a { color:var(--accent); text-underline-offset:2px; }

  .pill { display:inline-block; padding:1px 7px; border-radius:5px; font-size:11px; border:1px solid var(--line); color:var(--muted); white-space:nowrap; }
  .pill.ok { color:var(--ok); border-color:color-mix(in srgb, var(--accent) 32%, transparent); background:color-mix(in srgb, var(--accent) 8%, transparent); }
  .pill.bad { color:var(--bad); border-color:color-mix(in srgb, var(--bad) 32%, transparent); background:color-mix(in srgb, var(--bad) 8%, transparent); }
  .pill.warn { color:var(--warn); border-color:color-mix(in srgb, var(--warn) 32%, transparent); background:color-mix(in srgb, var(--warn) 8%, transparent); }
  .pill.acc { color:var(--accent); border-color:color-mix(in srgb, var(--accent) 32%, transparent); background:var(--accent-dim); }
  .muted { color:var(--muted); } .err { color:var(--bad); }

  /* ---- skeletons, teaching, setup ---- */
  @media (prefers-reduced-motion: no-preference) { .skel { animation:pulse 1.5s ease-in-out infinite; } }
  @keyframes pulse { 0%,100% { opacity:1 } 50% { opacity:.5 } }
  .skel { background:var(--surface); border-radius:var(--r); height:42px; border-bottom:1px solid var(--line); }
  .skel.line { height:11px; border-radius:999px; border:none; }

  /* A teaching note is a footnote, not an alert. One muted line under the group header, with a
     hairline to mark it as commentary — four boxed callouts on first load read as clutter. */
  .teach {
    display:flex; gap:8px; align-items:baseline;
    padding:8px 16px 8px 45px; border-bottom:1px solid var(--line);
    font-size:11.5px; color:var(--faint); line-height:1.55; background:var(--tint-1);
  }
  .teach span { flex:1 1 auto; }
  .teach button { background:none; border:none; color:var(--faint); padding:0 3px; font-size:13px; line-height:1; flex:0 0 auto; }
  .teach button:hover { color:var(--fg); background:none; }

  .setupbar { display:flex; align-items:center; gap:12px; padding:8px 16px; border-bottom:1px solid var(--line); font-size:11.5px; color:var(--faint); background:var(--panel); }
  .setupbar b { color:var(--accent); font-weight:550; }

  .gate { max-width:400px; margin:16vh auto 0; }
  .gate h1 { font-size:19px; margin:0 0 7px; font-weight:560; letter-spacing:-.02em; }
  .gate p { color:var(--muted); font-size:13px; margin:0 0 16px; line-height:1.6; }
  .gate .field { display:flex; gap:7px; }
  .gate input { flex:1; padding:7px 10px; }

  /* ---- 0.15.0: lifecycle strip, next action, guide dock, first screen ---- */
  .verdict .facts .pill { padding:2px 9px; border-radius:99px; }
  .lifecycle { list-style:none; margin:20px 0 0; padding:0; display:grid;
    grid-template-columns:repeat(4,minmax(0,1fr)); gap:6px; }
  .lifecycle li { border-top:3px solid var(--line-strong); padding-top:7px; font-size:12px;
    color:var(--faint); min-width:0; }
  .lifecycle li b { display:block; color:var(--muted); font-weight:500; font-size:12.5px; }
  .lifecycle li.done { border-top-color:var(--accent); }
  .lifecycle li.done b, .lifecycle li.cur b { color:var(--fg); }
  .lifecycle li.cur { border-top-color:var(--fg); }
  .lifecycle li.red { border-top-color:var(--bad); }
  .next-card { margin-top:18px; padding:16px 18px; border-radius:12px;
    border:1px solid color-mix(in srgb, var(--accent) 30%, transparent); background:color-mix(in srgb, var(--accent) 6%, transparent); }
  .next-card h2 { margin:0; font-size:15px; font-weight:600; letter-spacing:-.018em; }
  .next-card .why { margin:5px 0 13px; color:var(--muted); font-size:13px; line-height:1.55;
    max-width:66ch; }
  .next-card .row-actions { margin-bottom:0; }
  .next-card button, .gd-card button, .gd-choice button, .choice button {
    border-radius:99px; padding:6px 14px; }
  button[data-act]:disabled { opacity:.72; cursor:progress; }
  .out { margin:11px 0 0; font-size:12.5px; line-height:1.5; }
  .out.ok { color:var(--ok); } .out.bad { color:var(--bad); } .out.warn { color:var(--warn); }
  .hint { margin-top:14px; padding:11px 13px; border-radius:var(--r-lg);
    border:1px solid var(--line-strong); background:var(--surface); font-size:13px; line-height:1.55; }
  .hint .lab { font-size:10.5px; letter-spacing:.07em; text-transform:uppercase;
    color:var(--muted); margin-bottom:3px; }
  .rebaseline { margin-top:10px; display:flex; flex-wrap:wrap; gap:10px; align-items:center; }
  .rebaseline .note { margin:0; }
  .ba { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; margin-top:14px; }
  .ba > div { border:1px solid var(--line); border-radius:10px; padding:12px; background:var(--surface);
    display:flex; flex-direction:column; gap:3px; min-width:0; }
  .ba small { color:var(--faint); font-size:11.5px; }
  .ba b { font-size:17px; font-weight:600; letter-spacing:-.015em; font-variant-numeric:tabular-nums; }
  .ba span { color:var(--muted); font-size:12px; }
  .ba .r b { color:var(--bad); } .ba .g b { color:var(--accent); }
  pre.diffview span { display:block; }
  .whys { margin-top:14px; display:flex; flex-direction:column; gap:6px; }
  details.why summary { cursor:pointer; width:max-content; max-width:100%; color:var(--muted);
    font-size:12.5px; }
  details.why summary:hover { color:var(--fg); }
  details.why p { margin:6px 0 4px 14px; color:var(--muted); font-size:12.5px; line-height:1.6;
    max-width:70ch; }
  pre.diffview .add { color:var(--ok); background:color-mix(in srgb, var(--accent) 8%, transparent); }
  pre.diffview .del { color:var(--bad); background:color-mix(in srgb, var(--bad) 8%, transparent); }

  .guide-slot { display:contents; }
  .guide-dock { position:fixed; z-index:50; right:0; top:var(--guide-top,45px); bottom:0;
    width:300px; overflow:auto; display:flex; flex-direction:column; gap:16px;
    padding:18px 16px 16px; background:var(--panel); border-left:1px solid var(--line);
    font-size:13px; line-height:1.5; }
  .content.guided { padding-right:300px; }
  .gd-head { order:-2; display:flex; align-items:baseline; gap:8px; }
  .gd-head h2 { margin:0; font-size:13.5px; font-weight:600; letter-spacing:-.012em; }
  .gd-count { font-size:11.5px; color:var(--faint); }
  .gd-hide { margin-left:auto; background:none; border:none; color:var(--muted); padding:2px 4px;
    font-size:12px; }
  .gd-hide:hover { background:none; color:var(--fg); }
  .gd-prog { order:-1; display:grid; grid-template-columns:repeat(4,1fr); gap:4px; }
  .gd-prog i { height:4px; border-radius:99px; background:var(--line-strong); }
  .gd-prog i.d { background:var(--accent); } .gd-prog i.c { background:var(--fg); }
  .gd-steps { list-style:none; margin:0; padding:0; display:flex; flex-direction:column; gap:15px; }
  .gd-step { display:grid; grid-template-columns:22px minmax(0,1fr); gap:10px; align-items:start; }
  .gd-step .ic { width:22px; height:22px; border-radius:99px; border:1px solid var(--line-strong);
    display:grid; place-items:center; font-size:11px; color:var(--faint);
    font-variant-numeric:tabular-nums; }
  .gd-step.d .ic { background:var(--accent-solid); border-color:var(--accent-solid); color:var(--accent-fg); }
  .gd-step.c .ic { border-color:var(--fg); color:var(--fg); }
  .gd-step .gb { min-width:0; }
  .gd-step .gt { display:block; color:var(--muted); font-size:13px; padding-top:1px; }
  .gd-step.d .gt, .gd-step.c .gt { color:var(--fg); font-weight:500; }
  .gd-step small { display:block; color:var(--faint); font-size:12px; margin-top:2px; }
  .gd-step .gb > button { margin-top:8px; }
  .gd-card { margin-top:9px; padding:12px; border:1px solid var(--line-strong); border-radius:10px;
    background:var(--bg); display:flex; flex-direction:column; align-items:flex-start; gap:10px; }
  .gd-card p { margin:0; font-size:12.5px; color:var(--muted); }
  .gd-card .out { margin:0; }
  .gd-small { font-size:11.5px !important; color:var(--faint) !important; }
  .gd-finish { display:flex; flex-direction:column; gap:10px; padding-top:14px;
    border-top:1px solid var(--line); }
  .gd-finish p { margin:0; font-size:12.5px; color:var(--muted); overflow-wrap:anywhere; }
  .gd-next { margin:6px 0 0; font-size:13px; font-weight:600; }
  .gd-choice { display:flex; flex-direction:column; align-items:flex-start; gap:6px; padding:11px 12px;
    border:1px solid var(--line-strong); border-radius:10px; background:var(--bg); }
  .gd-choice span { font-size:12px; color:var(--muted); }
  .gd-choice button { order:3; }
  .gd-finish .fo-1 { order:1; } .gd-finish .fo-2 { order:2; } .gd-finish .fo-3 { order:3; }
  .gd-finish .fo-4 { order:4; } .gd-finish .fo-5 { order:5; } .gd-finish .fo-6 { order:6; }
  .gd-finish .fo-7 { order:7; }
  .gd-finish .link { text-align:left; color:var(--muted); font-size:12px; }
  .gd-foot { order:3; margin-top:auto; display:flex; justify-content:space-between; gap:10px;
    align-items:center; font-size:11.5px; color:var(--faint); }
  .gd-foot .link { color:var(--muted); font-size:11.5px; }
  .guide-dock.min { top:auto; bottom:14px; right:14px; width:auto; padding:0; overflow:visible;
    background:none; border:none; }
  .gd-min { display:flex; align-items:center; gap:10px; border-radius:99px; padding:8px 8px 8px 15px;
    background:var(--raised); border:1px solid color-mix(in srgb, var(--accent) 35%, transparent);
    box-shadow:0 14px 34px -16px var(--shadow); font-size:12.5px; }
  .gd-min span { color:var(--muted); }
  .gd-min .gd-show { color:var(--accent); padding:2px 8px 2px 2px; font-weight:550; }
  .content.guided-min { padding-bottom:64px; }
  .snav.gnav { margin-top:12px; border:1px solid color-mix(in srgb, var(--accent) 30%, transparent); background:color-mix(in srgb, var(--accent) 6%, transparent);
    color:var(--fg); }
  .snav.gnav .ct { color:var(--accent); }
  .cmd { display:flex; align-items:center; justify-content:space-between; gap:10px;
    background:var(--bg); border:1px solid var(--line-strong); border-radius:8px; padding:5px 5px 5px 10px; }
  .cmd code { font-size:12px; color:var(--fg); white-space:nowrap; overflow-x:auto; min-width:0; }
  .gd-finish .cmd code { white-space:pre-wrap; overflow-wrap:anywhere; font-size:11.5px; }
  .cmd .prompt { color:var(--accent); }
  code.nowrap { white-space:nowrap; font-size:11.5px; color:var(--muted); }
  .cmd button { flex:0 0 auto; padding:3px 9px; font-size:11.5px; }

  .first { max-width:840px; padding-top:44px; }
  .first h1 { margin:0; font-size:24px; font-weight:600; letter-spacing:-.028em; line-height:1.2; }
  .first .lede { color:var(--muted); font-size:14px; line-height:1.6; max-width:60ch; margin:9px 0 0; }
  .choose { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; margin-top:26px; }
  .choice { display:flex; flex-direction:column; gap:12px; padding:18px; border-radius:14px;
    border:1px solid var(--line); background:var(--surface); min-width:0; }
  .choice.pick { border-color:color-mix(in srgb, var(--accent) 40%, transparent); background:color-mix(in srgb, var(--accent) 6%, transparent); }
  .choice h2 { margin:0; font-size:16px; font-weight:600; letter-spacing:-.02em; }
  .choice p { margin:0; color:var(--muted); font-size:13px; line-height:1.55; }
  .choice .note { margin:0; }
  .choice .row-actions { margin:auto 0 0; }

  /* ---- the Setup page (screen E): four numbered tracks on one rail ---- */
  .sp { max-width:760px; padding-top:40px; }
  .sp h1 { margin:0; font-size:24px; font-weight:600; letter-spacing:-.028em; line-height:1.2;
    overflow-wrap:anywhere; }
  .sp-lede { color:var(--muted); font-size:14px; line-height:1.6; margin:9px 0 0; max-width:62ch; }
  .sp-steps, .sp-summary { list-style:none; margin:26px 0 0; padding:0; counter-reset:none; }
  .sp-step { display:grid; grid-template-columns:30px minmax(0,1fr); gap:16px; position:relative;
    padding:0 0 26px; }
  /* The rail: a hairline joining each number to the next, lit once the step is done. */
  .sp-step::before { content:""; position:absolute; left:14px; top:32px; bottom:4px; width:1px;
    background:var(--line-strong); }
  .sp-step:last-child::before { display:none; }
  .sp-step.d::before { background:linear-gradient(var(--accent), color-mix(in srgb, var(--accent) 18%, transparent)); }
  .sp-num { width:30px; height:30px; border-radius:50%; display:grid; place-items:center;
    border:1px solid var(--line-strong); color:var(--muted); font-size:12.5px; font-weight:600;
    font-variant-numeric:tabular-nums; background:var(--bg); position:relative; }
  .sp-step.d .sp-num { border-color:color-mix(in srgb, var(--accent) 50%, transparent); color:var(--ok); background:var(--accent-dim); }
  .sp-step.c .sp-num { border-color:var(--fg); color:var(--fg);
    box-shadow:0 0 0 4px var(--tint-2); }
  .sp-main { min-width:0; display:flex; flex-direction:column; gap:11px; padding-top:4px; }
  .sp-top { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
  .sp-top h2 { margin:0; font-size:16px; font-weight:600; letter-spacing:-.02em; }
  .sp-top .pill { margin-left:auto; border-radius:99px; padding:2px 9px; }
  .sp-step.d .sp-top h2 { color:var(--muted); font-weight:550; }
  .sp-line, .sp-text { margin:-4px 0 0; color:var(--muted); font-size:13px; line-height:1.55;
    max-width:66ch; }
  .sp-text { margin:0; }
  .sp-step.c .sp-main { padding:16px 18px 18px; margin-top:-4px; border-radius:14px;
    border:1px solid var(--line-strong); background:var(--surface); }
  .sp-step.c .sp-line { margin:-4px 0 0; color:var(--fg); }
  .sp-main > .row-actions { margin:0; }
  .sp-main p, .sp-main .note, .sp-main .out { margin:0; }
  .sp-main button.primary, .sp-main button.ghost { border-radius:99px; padding:6px 14px; }
  .sp-main .cmd button { padding:3px 9px; }
  /* A command wraps rather than scrolls: Copy is right there, and a clipped flag reads as
     the whole command. */
  .sp .cmd code { white-space:pre-wrap; overflow-wrap:anywhere; }
  .sp-hint { color:var(--faint); font-size:12px; line-height:1.5; }
  .sp-fields { display:flex; flex-direction:column; gap:12px; }
  .sp-field { display:flex; flex-direction:column; gap:5px; max-width:440px; }
  .sp-lab { font-size:13px; color:var(--fg); }
  .sp-field input { width:100%; padding:7px 10px; font-size:13px; background:var(--bg);
    border-color:var(--line-strong); }
  .sp-field input:focus-visible { border-color:var(--accent); }
  .sp-main > .link { align-self:flex-start; }
  .sp-tabs { display:inline-flex; align-self:flex-start; padding:3px; gap:2px; border-radius:99px;
    border:1px solid var(--line); background:var(--bg); flex-wrap:wrap; }
  .sp-tabs .seg { border:none; background:none; border-radius:99px; padding:4px 12px;
    color:var(--muted); font-size:12.5px; }
  .sp-tabs .seg:hover { color:var(--fg); background:var(--tint-2); }
  .sp-tabs .seg.on { background:var(--raised); color:var(--fg); box-shadow:inset 0 0 0 1px var(--line-strong); }
  .sp-change[open] { display:flex; flex-direction:column; gap:11px; }
  .sp-change p { margin:0; }
  .sp-main details.why pre { max-height:260px; overflow:auto; margin:8px 0; font-size:11.5px; }
  .sp-env { display:flex; flex-direction:column; gap:6px; }
  .sp-secrets { display:flex; flex-direction:column; gap:7px; padding:12px; border-radius:10px;
    border:1px solid color-mix(in srgb, var(--accent) 30%, transparent); background:color-mix(in srgb, var(--accent) 6%, transparent); }
  .sp-secret { display:grid; grid-template-columns:minmax(0,190px) minmax(0,1fr) auto; gap:10px;
    align-items:center; }
  .sp-secret b { font:500 11.5px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; color:var(--muted); }
  .sp-secret code { font-size:12px; color:var(--fg); overflow-wrap:anywhere; min-width:0; }
  .sp-secret button { padding:3px 9px; font-size:11.5px; }
  .sp-summary { display:flex; flex-direction:column; border:1px solid var(--line);
    border-radius:14px; background:var(--surface); overflow:hidden; }
  .sp-summary li { display:grid; grid-template-columns:24px minmax(0,190px) minmax(0,1fr); gap:12px;
    align-items:center; padding:12px 16px; border-top:1px solid var(--line); font-size:13px; }
  .sp-summary li:first-child { border-top:none; }
  .sp-summary .sp-num { width:22px; height:22px; font-size:11px; border-color:color-mix(in srgb, var(--accent) 50%, transparent);
    color:var(--ok); background:var(--accent-dim); }
  .sp-summary b { font-weight:550; }
  .sp-summary li > span:last-child { color:var(--muted); }
  .sp > .link { margin-top:14px; }
  .sp > .box { margin-top:22px; }

  /* ---- Needs you (screen F): open failures grouped by the next thing to do ---- */
  .ny { max-width:1000px; padding-top:36px; }
  .ny-top { display:flex; flex-wrap:wrap; align-items:baseline; gap:8px 28px;
    padding-bottom:22px; margin-bottom:22px; border-bottom:1px solid var(--line); }
  .ny-top h1 { margin:0; font-size:26px; font-weight:600; letter-spacing:-.03em; line-height:1.15; }
  .ny-top h1 b { color:var(--accent); font-weight:650; font-variant-numeric:tabular-nums;
    margin-right:1px; }
  .ny-sub { flex:1 0 100%; margin:0; color:var(--muted); font-size:13.5px; max-width:72ch; }
  /* The tiles: one number each, its words under it, a note only when the host can back it. */
  .ny-stats { list-style:none; margin:0 0 16px; padding:0; display:grid; gap:10px;
    grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); }
  .ny-kpi { background:var(--surface); border:1px solid var(--line); border-radius:12px;
    padding:12px 14px; box-shadow:var(--card-shadow); }
  .ny-kpi b { display:block; font-size:24px; font-weight:600; letter-spacing:-.02em; line-height:1.15;
    color:var(--fg); font-variant-numeric:tabular-nums; }
  .ny-kpi span { display:block; color:var(--muted); font-size:13px; }
  .ny-kpi small { display:block; margin-top:3px; color:var(--faint); font-size:12px; }
  /* The role switch on a page, and the app filter: toggle buttons, the chosen one pressed. */
  .rolebar { display:none; flex-wrap:wrap; gap:6px; margin-bottom:16px; }
  .rolebtn, .afchip { border:1px solid var(--line-strong); background:none; color:var(--muted);
    border-radius:99px; padding:5px 12px; font-size:12.5px; min-height:32px; }
  .rolebtn[aria-pressed="true"], .afchip[aria-pressed="true"] { background:var(--tint-3);
    color:var(--fg); font-weight:550; border-color:var(--accent); }
  .afilter { display:flex; flex-wrap:wrap; gap:6px; margin:0 0 16px; }
  .ny-group { background:var(--surface); border:1px solid var(--line); border-radius:14px;
    margin-bottom:14px; box-shadow:var(--card-shadow); }
  .ny-gh { display:grid; grid-template-columns:auto auto minmax(0,1fr); align-items:center;
    column-gap:9px; padding:14px 18px 13px; border-bottom:1px solid var(--line); }
  .ny-gh h2 { margin:0; font-size:14.5px; font-weight:600; letter-spacing:-.015em;
    display:flex; align-items:center; gap:9px; }
  .ny-dot { width:8px; height:8px; border-radius:3px; flex:0 0 auto; background:var(--faint); }
  .t-bad .ny-dot { background:var(--bad); } .t-acc .ny-dot { background:var(--accent); }
  .t-warn .ny-dot { background:var(--warn); }
  .ny-ct { font-size:11.5px; color:var(--muted); border:1px solid var(--line-strong);
    border-radius:99px; padding:0 7px; line-height:18px; font-variant-numeric:tabular-nums; }
  .ny-gh p { grid-column:1 / -1; margin:3px 0 0 17px; color:var(--muted); font-size:12.5px;
    line-height:1.5; }
  .ny-rows { list-style:none; margin:0; padding:0; container-type:inline-size; }
  /* The row's columns need about 680px. Beside the sidebar and an open guide the list can
     be far narrower than the window, so the row reflows on the list's own width. */
  @container (max-width: 680px) {
    .ny-row { grid-template-columns:minmax(0,1fr) auto; gap:8px 12px; padding:13px 14px; }
    .ny-row > button { justify-self:end; }
    .ny-main, .ny-fix { grid-column:1 / -1; }
    .ny-title { white-space:normal; }
    .ny-wait { text-align:left; }
  }
  /* A fixed button column keeps people and age aligned from one group to the next. */
  .ny-row { display:grid; grid-template-columns:minmax(0,1fr) 200px 84px 152px; align-items:center;
    gap:16px; padding:12px 18px; border-top:1px solid var(--line);
    transition:background-color .12s var(--ease); }
  .ny-row:first-child { border-top:none; }
  .ny-row:hover { background:var(--tint-1); }
  .ny-rows .ny-row:last-child { border-radius:0 0 13px 13px; }
  .ny-main { min-width:0; display:flex; flex-direction:column; align-items:flex-start; gap:2px; }
  .ny-title { background:none; border:none; padding:0; text-align:left; max-width:100%;
    font-size:13.5px; font-weight:500; color:var(--fg); letter-spacing:-.008em;
    white-space:nowrap; overflow:hidden; text-overflow:ellipsis; border-radius:4px; }
  .ny-title.mono { font-size:12.5px; }
  .ny-title:hover { background:none; text-decoration:underline; text-underline-offset:3px;
    text-decoration-color:var(--line-strong); }
  .ny-why { font-size:12.5px; color:var(--muted); line-height:1.45; }
  .ny-meta { font-size:12px; color:var(--muted); }
  .ny-fix { display:flex; flex-direction:column; align-items:flex-start; gap:4px; min-width:0; }
  .ny-link { font-size:12px; color:var(--muted); overflow-wrap:anywhere; }
  .ny-link a { color:var(--accent); text-decoration:underline; text-underline-offset:2px; }
  .ny-wait { font-size:12.5px; color:var(--fg); text-align:right; white-space:nowrap;
    font-variant-numeric:tabular-nums; }
  .ny-wait small { display:block; font-size:11px; color:var(--faint); }
  .ny-row > button { border-radius:99px; padding:6px 14px; white-space:nowrap; justify-self:end; }
  .ny-lead { display:flex; align-items:center; gap:18px; margin-bottom:16px; padding:16px 18px;
    border-radius:14px; border:1px solid color-mix(in srgb, var(--accent) 30%, transparent);
    background:var(--accent-dim); box-shadow:var(--card-shadow); }
  .ny-lead-text { flex:1 1 auto; min-width:0; }
  .ny-lead-k { margin:0 0 3px; font-size:10.5px; letter-spacing:.07em; text-transform:uppercase;
    color:var(--accent); }
  .ny-lead h2 { margin:0; font-size:15px; font-weight:600; letter-spacing:-.018em; }
  .ny-lead-text > p:last-child { margin:4px 0 0; color:var(--muted); font-size:12.5px;
    line-height:1.5; }
  .ny-lead button { flex:0 0 auto; border-radius:99px; padding:6px 14px; }
  .ny-empty { padding:6px 0; }
  .ny-empty p { margin:0 0 14px; color:var(--muted); font-size:14px; }
  /* ---- Support, Security and Leadership pages ---- */
  .ny-kpi b.long { font-size:18px; line-height:1.3; overflow-wrap:anywhere; }
  .ny-kpi small + small { margin-top:1px; }
  .rv-search { display:flex; flex-wrap:wrap; gap:8px; margin:0 0 16px; }
  .rv-input { flex:1 1 260px; max-width:420px; padding:9px 12px; font-size:14px; border-radius:8px;
    background:var(--surface); border-color:var(--line-strong); }
  .rv-search button { border-radius:99px; padding:7px 18px; }
  .rv-result { margin:0 0 16px; }
  .rv-result > p { margin:0; font-size:13.5px; }
  .rv-card { background:var(--surface); border:1px solid var(--line); border-radius:14px;
    margin-bottom:14px; box-shadow:var(--card-shadow); overflow:hidden; }
  .rv-ch { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:baseline;
    gap:2px 14px; padding:11px 18px; background:var(--tint-2); font-size:12.5px;
    color:var(--muted); }
  .rv-ch h2 { margin:0; font-size:13.5px; font-weight:600; color:var(--fg);
    letter-spacing:-.01em; overflow-wrap:anywhere; }
  .rv-ch h2:focus-visible { outline-offset:3px; }
  .rv-kv { display:grid; grid-template-columns:max-content minmax(0,1fr); gap:10px 22px;
    margin:0; padding:14px 18px; font-size:13.5px; }
  .rv-kv dt { color:var(--muted); }
  .rv-kv dd { margin:0; color:var(--fg); }
  .rv-say { margin:0 18px 16px; padding:10px 14px; border-left:3px solid var(--accent-solid);
    background:var(--accent-dim); border-radius:0 8px 8px 0; font-size:13.5px; line-height:1.55; }
  .rv-say b { font-weight:600; }
  .rv-empty { margin:0; padding:14px 18px; color:var(--muted); font-size:13.5px; }
  .rv-empty p { margin:0 0 8px; }
  .rv-scroll { overflow-x:auto; }
  .rv-table th, .rv-table td { padding:10px 18px; border-top:1px solid var(--line); font-size:13px;
    vertical-align:middle; }
  .rv-table th { border-top:none; font-size:12px; }
  .rv-table td.n, .rv-table th.n { text-align:right; white-space:nowrap;
    font-variant-numeric:tabular-nums; }
  .rv-table .ny-title { white-space:normal; text-overflow:clip; }
  .rv-table button.ghost { border-radius:99px; padding:5px 13px; white-space:nowrap; }
  .rv-table button.ghost:disabled, .rv-block button.ghost:disabled { opacity:.55; cursor:not-allowed; }
  .rv-cols { display:grid; grid-template-columns:minmax(0,1.55fr) minmax(0,1fr); gap:14px;
    align-items:start; }
  .rv-cols > .rv-card { margin-bottom:0; }
  .rv-blocks { display:grid; }
  .rv-block { padding:14px 18px; border-top:1px solid var(--line); }
  .rv-blocks > :first-child { border-top:none; }
  .rv-block h3 { margin:0 0 4px; font-size:13px; font-weight:600; }
  .rv-label { display:block; margin:10px 0 4px; font-size:12.5px; color:var(--muted); }
  .rv-block .rv-input { display:block; width:100%; max-width:none; }
  .rv-block .row-actions { margin:12px 0 0; }
  .rv-block button.ghost { border-radius:99px; padding:6px 14px; }
  .rv-note { margin:6px 0 0; font-size:12.5px; color:var(--muted); line-height:1.5; }
  .rv-card > .rv-note { padding:0 18px 14px; margin:0; }
  .rv-pad { padding:4px 18px 14px; margin:0; }
  .rv-live { margin:8px 0 0; font-size:12.5px; color:var(--muted); min-height:1px; }
  .rv-card > .rv-live { padding:0 18px 12px; margin:0; }
  .rv-live:empty { display:none; }
  .rv-json-wrap { margin-top:10px; display:grid; gap:8px; justify-items:start; }
  .rv-json-wrap button { border-radius:99px; padding:5px 13px; }
  .rv-json { width:100%; max-height:300px; user-select:text; white-space:pre; word-break:normal;
    overflow:auto; }
  .rv-weeks { list-style:none; margin:0; padding:12px 18px 6px; display:grid; gap:9px; }
  .rv-week { display:grid; grid-template-columns:96px minmax(0,1fr) 62px; gap:12px;
    align-items:center; font-size:12.5px; color:var(--muted); }
  .rv-wv { text-align:right; font-variant-numeric:tabular-nums; color:var(--fg); }
  .rv-wv.muted { color:var(--muted); font-size:12px; }
  .rv-track { height:12px; border-radius:99px; background:var(--tint-2); overflow:hidden; }
  .rv-track i { display:block; height:100%; border-radius:99px; background:var(--accent-solid); }
  .rv-track.nodata { background:none; border:1px dashed var(--line-strong); }
  @media (max-width: 640px) {
    .ny { padding-top:24px; }
    .ny-top { flex-direction:column; align-items:flex-start; gap:10px; padding-bottom:18px; }
    .ny-top h1 { font-size:22px; }
    .ny-stats { grid-template-columns:repeat(2, minmax(0,1fr)); }
    .ny-gh { padding:13px 14px 12px; }
    .ny-row { grid-template-columns:minmax(0,1fr) auto; gap:8px 12px; padding:13px 14px; }
    .ny-row > button { justify-self:end; }
    .ny-main, .ny-fix { grid-column:1 / -1; }
    .ny-title { white-space:normal; }
    .ny-wait { text-align:left; }
    .ny-lead { flex-direction:column; align-items:flex-start; gap:12px; padding:14px; }
    .rv-hide-s { display:none; }
    .rv-week { grid-template-columns:78px minmax(0,1fr) 56px; gap:9px; }
    .rv-kv { grid-template-columns:minmax(0,1fr); gap:2px; }
    .rv-kv dd { margin-bottom:10px; }
    .rv-table th, .rv-table td { padding:10px 12px; }
  }
  @media (max-width: 900px) {
    .rv-cols { grid-template-columns:minmax(0,1fr); }
    .rv-cols > .rv-card { margin-bottom:14px; }
  }

  @media (max-width: 900px) {
    .guide-dock:not(.min) { top:auto; left:0; width:auto; max-height:46vh; border-left:none;
      border-top:1px solid var(--line-strong); border-radius:14px 14px 0 0;
      box-shadow:0 -18px 40px -22px var(--shadow); }
    .content.guided { padding-right:0; padding-bottom:46vh; }
    .guide-dock.min { left:12px; right:12px; }
    .gd-min { width:100%; justify-content:space-between; }
  }
  @media (min-width: 861px) and (max-width: 900px) {
    .guide-dock:not(.min) { left:var(--sidebar); }
  }
  @media (max-width: 640px) {
    .choose { grid-template-columns:1fr; }
    .lifecycle { grid-template-columns:repeat(2,minmax(0,1fr)); row-gap:12px; }
    .ba { grid-template-columns:1fr; }
    .first { padding-top:28px; }
    .sp { padding-top:26px; }
    .sp h1 { font-size:21px; }
    .sp-step { grid-template-columns:24px minmax(0,1fr); gap:11px; }
    .sp-step::before { left:11px; top:28px; }
    .sp-num { width:24px; height:24px; font-size:11.5px; }
    .sp-step.c .sp-main { padding:13px 13px 15px; }
    .sp-top .pill { margin-left:0; }
    .sp-secret { grid-template-columns:minmax(0,1fr) auto; }
    .sp-secret b { grid-column:1 / -1; }
    .sp-summary li { grid-template-columns:22px minmax(0,1fr); row-gap:2px; }
    .sp-summary li > span:last-child { grid-column:2; }
  }

  @media (max-width: 860px) {
    .rolebar { display:flex; }
    body { overflow:auto; }
    aside.sidebar { display:none; }
    main.view { height:auto; }
    /* Counts are a convenience, not navigation: drop them before the breadcrumb truncates. */
    #statusbar { display:none; }
    .detail { padding:18px 16px 48px; }
  }
</style>
</head>
<body>
<div class="grain" aria-hidden="true"></div>

<aside class="sidebar">
  <div class="brandrow">
    <span class="mark" aria-hidden="true"></span>
    <b>StepStitch</b>
    <span class="env">operator console</span>
  </div>

  <div class="sgroup" id="rolenav" role="group" aria-label="View as"></div>
  <div class="sgroup" id="nav" role="navigation" aria-label="Sections"></div>
  <div class="sgroup" id="stagenav"></div>

  <!-- The pipeline, stated twice. Both registers ship in the document — the technical one names
       the real artefacts for an engineer, the plain one is what everyone else follows — and the
       technical-detail toggle decides which is shown. -->
  <div class="sgroup" id="flow-tech" hidden>
    <p class="slabel">How it works</p>
    <p class="legend"><i>Customer bug</i><i>privacy scrub</i><i>replayability score</i><i>Playwright repro</i><i>draft ticket/PR</i><i>verified fix</i></p>
  </div>
  <div class="sgroup" id="flow-plain">
    <p class="slabel">How it works</p>
    <p class="legend"><i>Someone reports a bug</i><i>Personal details are stripped</i><i>We check it can be reproduced</i><i>A test is written for it</i><i>A ticket is drafted</i><i>The fix is proven</i></p>
  </div>

  <div class="sfoot">
    <div class="privacy" id="privacy">
      <strong>Structural evidence only.</strong>
      StepStitch never captures, ever:
      <span class="never">screens</span>, <span class="never">input values</span>,
      <span class="never">page text</span>, <span class="never">raw URLs</span>,
      <span class="never">request bodies</span>, <span class="never">cookies &amp; headers</span>.
    </div>
    <div class="guarantees">
      Operator console &middot; every read and config change is audited &middot; records are
      scrubbed server-side before storage &middot; drafts are previews, nothing is sent &middot;
      evidence is never edited or deleted here.
    </div>
  </div>
</aside>

<main class="view" id="view">
  <div class="demobar" id="demobar" role="status" hidden>
    <b>Synthetic demo</b>
    <span id="demobartext"></span>
  </div>
  <div class="topbar">
    <div class="crumbs" id="crumbs"></div>
    <span class="spacer"></span>
    <button class="searchbtn" id="searchbtn">
      <span>Search failures</span><span class="kbd">&#8984;K</span>
    </button>
    <input id="search" type="search" aria-label="Search failures" autocomplete="off" tabindex="-1">
    <label class="switch" for="techtoggle">
      <input type="checkbox" id="techtoggle">
      <span>Technical</span>
    </label>
    <span class="status" id="statusbar" aria-live="polite"></span>
    <button id="tokenbtn" class="ghost">Disconnect</button>
  </div>
  <div class="content" id="content" aria-live="polite" aria-busy="false"></div>
</main>

<script nonce="__CSP_NONCE__">
(function () {
  "use strict";

  // The console is served at "<mount>/dashboard" — at the root for the real host, under
  // /demo for the public demo copy, and under the site's own path when proxied. Deriving the
  // API base from our own URL means one template works at every mount point, with nothing to
  // keep in sync. DEMO is substituted server-side (server/demo.py:render_dashboard).
  var ROOT = location.pathname.replace(/\/dashboard\/?$/, "");
  var API = ROOT + "/api/stepstitch/v1";
  var ADMIN = ROOT + "/admin";
  var DEMO = __DEMO_MODE__;
  var viewEl = document.getElementById("content");
  var navEl = document.getElementById("nav");
  var roleNavEl = document.getElementById("rolenav");
  var stageNavEl = document.getElementById("stagenav");
  var crumbsEl = document.getElementById("crumbs");
  // The demo needs no credential; a placeholder keeps the transport code identical.
  var token = DEMO ? "demo" : (sessionStorage.getItem("ss_token") || "");
  // StepStitch Local pairing: `stepstitch start` opens /dashboard#ss=<token> so the
  // developer never handles the generated credential. Fragments are never sent to the
  // server or its logs; adopt into sessionStorage (same place a pasted token lives)
  // and strip the URL immediately so it cannot be bookmarked or shared by copy/paste.
  function adoptPairingToken() {
    if (DEMO || !location.hash || location.hash.indexOf("#ss=") !== 0) return false;
    token = decodeURIComponent(location.hash.slice(4));
    try { sessionStorage.setItem("ss_token", token); } catch (e) { /* private mode */ }
    try { history.replaceState(null, "", location.pathname + location.search); } catch (e) {}
    return true;
  }
  adoptPairingToken();
  // Also on hashchange: restarting `stepstitch start` mints a new token, and a developer
  // with the console already open follows the new link in that same tab. Only the hash
  // changes, so without this the page keeps the dead token and answers 401 — with no
  // clue that the fix is simply a reload.
  window.addEventListener("hashchange", function () {
    if (adoptPairingToken()) location.reload();
  });

  // ---- operator preferences -------------------------------------------------------------
  // Persisted in localStorage (preferences, not credentials — the token stays in
  // sessionStorage). `tech` defaults to FALSE: the operator who most needs plain language is
  // exactly the one who would not think to go looking for a toggle.
  function pref(key, fallback) {
    try { var v = localStorage.getItem("ss_" + key); return v === null ? fallback : v === "1"; }
    catch (e) { return fallback; }
  }
  // A switch stores "1" or "0"; a text choice (the role, the app filter) stores its own text.
  function setPref(key, on) {
    try {
      localStorage.setItem("ss_" + key, typeof on === "string" ? on : (on ? "1" : "0"));
    } catch (e) { /* private mode */ }
  }
  function prefText(key, fallback) {
    try { var v = localStorage.getItem("ss_" + key); return v === null ? fallback : v; }
    catch (e) { return fallback; }
  }
  var tech = pref("tech", false);
  var query = "";
  var lastStatus = null;

  // ---- DOM construction -----------------------------------------------------------------
  // Everything is built through el(). Text is set via textContent and attributes via
  // setAttribute, so values escape by construction and no markup string is ever concatenated.
  function el(tag, attrs, kids) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === "text") node.textContent = String(v);
        else if (k === "class") node.className = v;
        else if (k.slice(0, 2) === "on") node[k] = v;
        else node.setAttribute(k, String(v));
      });
    }
    (kids || []).forEach(function (kid) {
      if (kid === null || kid === undefined || kid === false) return;
      node.appendChild(typeof kid === "string" ? document.createTextNode(kid) : kid);
    });
    return node;
  }
  function svg(tag, attrs, kids) {
    var node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (attrs) Object.keys(attrs).forEach(function (k) { node.setAttribute(k, String(attrs[k])); });
    (kids || []).forEach(function (kid) { node.appendChild(kid); });
    return node;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  function esc(s) { return String(s === null || s === undefined ? "" : s); }
  function escAttr(s) { return esc(s); }
  // Only http(s) links are ever rendered; anything else (javascript:, data:) becomes null.
  function safeUrl(u) {
    if (!u) return null;
    var s = String(u).trim();
    return (/^https?:\/\//i).test(s) ? s : null;
  }
  // The rendered href is the value safeUrl() returned, never the caller's raw input — so the
  // scheme gate cannot be bypassed by a later edit that drops the early return.
  function extLink(rawUrl, label) {
    var runUrl = safeUrl(rawUrl);
    if (!runUrl) return null;
    return el("a", { href: escAttr(runUrl), target: "_blank", rel: "noopener noreferrer",
                     text: label || "CI run" });
  }

  // ---- fingerprint glyph ----------------------------------------------------------------
  // Six fingerprint fields become a 3x2 mark. Same shape, same glyph, always — so "these two
  // bugs are the same failure" is an eyeball operation across the whole board. A null field
  // renders hollow, which makes a thin fingerprint visibly thin.
  var FP_KEYS = ["route", "diagnostic_type", "failing_status", "exception_type",
                 "diagnostic_endpoint", "terminal_selector"];
  function hash32(str) {           // FNV-1a, deterministic and dependency-free
    var h = 2166136261;
    for (var i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = (h + (h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24)) >>> 0;
    }
    return h >>> 0;
  }
  function glyph(fp, size) {
    var s = size || 30, cell = s / 3, pad = cell * 0.18, r = cell / 2 - pad;
    var root = svg("svg", { width: s, height: s * 2 / 3, viewBox: "0 0 " + s + " " + (s * 2 / 3),
                            class: "glyph", "aria-hidden": "true" });
    FP_KEYS.forEach(function (key, i) {
      var cx = (i % 3) * cell + cell / 2, cy = Math.floor(i / 3) * cell + cell / 2;
      var raw = (fp || {})[key];
      if (raw === null || raw === undefined || raw === "") {
        root.appendChild(svg("circle", { cx: cx, cy: cy, r: r * 0.55,
          fill: "none", stroke: "var(--line)", "stroke-width": 1 }));
        return;
      }
      var h = hash32(key + ":" + String(raw));
      var shade = ["var(--accent)", "var(--accent-2)", "color-mix(in oklab, var(--accent) 55%, var(--fg))"][h % 3];
      var form = (h >> 3) % 4;
      if (form === 0) {
        root.appendChild(svg("circle", { cx: cx, cy: cy, r: r, fill: shade }));
      } else if (form === 1) {
        root.appendChild(svg("rect", { x: cx - r, y: cy - r, width: r * 2, height: r * 2,
          rx: r * 0.32, fill: shade }));
      } else if (form === 2) {
        root.appendChild(svg("polygon", {
          points: [cx, cy - r, cx + r, cy + r, cx - r, cy + r].join(" "), fill: shade }));
      } else {
        root.appendChild(svg("rect", { x: cx - r, y: cy - r * 0.42, width: r * 2,
          height: r * 0.84, rx: r * 0.42, fill: shade }));
      }
    });
    return root;
  }

  // ---- transport ------------------------------------------------------------------------
  function hdr() { return { "Authorization": "Bearer " + token }; }
  async function req(base, path, opts) {
    var o = opts || {};
    var res = await fetch(base + path, {
      method: o.method || "GET",
      headers: Object.assign({}, hdr(), o.headers || {}),
      body: o.body,
      // Forwarded so a long-running call (a local reproduction) can be cancelled.
      signal: o.signal
    });
    if (!res.ok) {
      var err = new Error("HTTP " + res.status + " on " + path);
      err.status = res.status;
      throw err;
    }
    return res.json();
  }
  function api(path, opts) { return req(API, path, opts); }
  function adminApi(path, opts) { return req(ADMIN, path, opts); }
  // The host answers 409 when an active token already has the name asked for.
  var NAME_TAKEN = "A token with that name already exists. Pick another name or revoke the old one.";
  function registerError(e) {
    return e && e.status === 409 ? new Error(NAME_TAKEN) : e;
  }
  function jsonPost(body) {
    return { method: "POST", headers: { "Content-Type": "application/json" },
             body: JSON.stringify(body) };
  }
  function jsonPut(body) {
    return { method: "PUT", headers: { "Content-Type": "application/json" },
             body: JSON.stringify(body) };
  }

  // ---- shared pieces --------------------------------------------------------------------
  function box(title, kids) {
    return el("div", { class: "box" }, [title ? el("h3", { text: title }) : null].concat(kids || []));
  }
  function kvTable(obj) {
    var body = el("tbody", {}, Object.keys(obj || {}).map(function (k) {
      var v = obj[k];
      return el("tr", {}, [
        el("td", { class: "k", text: k }),
        el("td", { text: v === null || v === undefined ? "—" : String(v) })
      ]);
    }));
    return el("table", {}, [body]);
  }
  // Copy text, and say so only when it really was copied. Without the Clipboard API (or when
  // it refuses), the text is selected in a hidden field and copied the older way; when that
  // fails too, the promise rejects with a plain sentence for the button to show.
  var COPY_FAILED = "Couldn't copy. This browser blocked the clipboard.";
  function copyByHand(text) {
    var area = el("textarea", { readonly: "readonly", "aria-hidden": "true",
                                style: "position:fixed;top:0;left:0;opacity:0" });
    area.value = text;
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    area.remove();
    if (!ok) throw new Error(COPY_FAILED);
  }
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).catch(function () { copyByHand(text); });
    }
    return Promise.resolve().then(function () { copyByHand(text); });
  }
  function selectContents(node) {
    if (!node || !window.getSelection) return false;
    var range = document.createRange();
    range.selectNodeContents(node);
    var sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    return true;
  }
  function copyBtn(getText, label) {
    var b = el("button", { class: "ghost", text: label || "Copy" });
    b.onclick = function () {
      copyText(getText()).then(function () { b.textContent = "Copied"; }, function () {
        // The text sits right beside the button: select it, so one keystroke copies it.
        var picked = selectContents(b.parentNode && b.parentNode.querySelector("code"));
        b.textContent = picked ? "Couldn't copy. It's selected."
                               : "Couldn't copy. Select the text and copy it yourself.";
      }).then(function () {
        setTimeout(function () { b.textContent = label || "Copy"; }, 1500);
      });
    };
    return b;
  }
  // Evidence has to be able to LEAVE the console — attached to a ticket, committed to a
  // repo, handed to an auditor. The endpoints set Content-Disposition, but they are admin-
  // gated, so a plain <a href> cannot carry the bearer token: fetch, then save the blob.
  // A blob: URL is same-origin data already in the document, so `default-src 'none'` is
  // satisfied without loosening the CSP.
  function downloadBtn(path, label, cls) {
    var b = el("button", { class: cls || "ghost", text: label });
    b.onclick = async function () {
      var original = b.textContent;
      b.disabled = true;
      b.textContent = "Preparing…";
      try {
        var res = await fetch(API + path, { headers: hdr() });
        if (!res.ok) throw new Error("HTTP " + res.status);
        var blob = await res.blob();
        var name = filenameFrom(res.headers.get("Content-Disposition")) || "stepstitch-export";
        var url = URL.createObjectURL(blob);
        var a = el("a", { href: url });
        a.download = name;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 0);
        b.textContent = "Downloaded";
      } catch (e) {
        b.textContent = "Download failed";
      }
      setTimeout(function () { b.textContent = original; b.disabled = false; }, 1800);
    };
    return b;
  }
  // Read the server-supplied name, then strip anything that is not a plain filename so a
  // header can never steer the write. The server sanitizes too; this is the second gate.
  function filenameFrom(disposition) {
    if (!disposition) return null;
    var m = /filename="([^"]+)"/.exec(disposition);
    if (!m) return null;
    return m[1].replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 128);
  }
  function emptyState(message, actionLabel, onAction) {
    var kids = [el("p", { text: message })];
    if (actionLabel) kids.push(el("button", { class: "primary", text: actionLabel, onclick: onAction }));
    return el("div", { class: "empty" }, kids);
  }
  // Skeletons shaped like what is arriving, so the layout does not jump when it lands.
  function skeleton(kind) {
    if (kind === "board") {
      return el("div", { class: "board" }, [0, 1, 2, 3, 4].map(function (i) {
        return el("div", { class: "col" }, [
          el("div", { class: "skel line", style: "width:60%" }),
          el("div", { class: "skel" }),
          i % 2 ? el("div", { class: "skel", style: "height:64px" }) : null
        ]);
      }));
    }
    return el("div", { class: "detail" }, [
      el("div", { class: "skel line", style: "width:34%;margin-bottom:14px" }),
      el("div", { class: "skel", style: "height:56px;margin-bottom:16px" }),
      el("div", { class: "grid2" }, [
        el("div", { class: "skel", style: "height:180px" }),
        el("div", { class: "skel", style: "height:180px" })
      ])
    ]);
  }
  function spinner(label) { return el("p", { class: "muted", text: label || "Loading…" }); }

  // A one-sentence explainer shown the first time a concept actually matters, then dismissed
  // for good. Teaching in place beats a tour nobody finishes.
  function teach(id, message) {
    if (pref("seen_" + id, false)) return null;
    var node = el("div", { class: "teach" }, [
      el("span", { text: message }),
      el("button", { text: "×", "aria-label": "Dismiss", onclick: function () {
        setPref("seen_" + id, true);
        if (node.parentNode) node.parentNode.removeChild(node);
      } })
    ]);
    return node;
  }

  // ---- plain language -------------------------------------------------------------------
  // The sentence itself comes from the service (humanize.py) and travels on the shape, so the
  // console never invents wording. These only decide WHICH of the two registers to show.
  function headlineFor(shape) {
    if (tech) return (shape.fingerprint || {}).route || "(no route)";
    return shape.plain_summary || (shape.fingerprint || {}).route || "Unknown failure";
  }
  // The vocabulary (spec section 9, the glossary on the review page): the plain words the
  // console shows for the system's internal names. The names themselves stay in the code, the
  // API, the enum values and the verdict codes; only what a person reads changes. The agent
  // packet's notes (agent_packet.py) use the same words. A CI token is the verify scope,
  // labelled in SCOPES as "CI token (can only report results)".
  var VOCAB = {
    shape: "failure",
    draft: "Test written",
    reproduced: "Fails as reported",
    confirmed_fixed: "Fix verified",
    needs_setup: "Needs one setting",
    held_out_failed: "Failed the hidden check",
    replayability: "How reliably it reproduces"
  };
  var CONFIDENCE = [
    [0.85, "Reliably reproducible"], [0.70, "Likely reproducible"],
    [0.55, "Might be reproducible"], [0.40, "Hard to reproduce"]
  ];
  function confidenceBand(score) {
    if (score === null || score === undefined) return "Not yet assessed";
    for (var i = 0; i < CONFIDENCE.length; i++) {
      if (score >= CONFIDENCE[i][0]) return CONFIDENCE[i][1];
    }
    return "Very hard to reproduce";
  }
  // Replayability warning codes, in the reader's terms. Mirrors humanize._WARNING_TEXT; an
  // unknown code falls back to the server's own detail string rather than disappearing.
  var WARNINGS = {
    templated_route_needs_fixture:
      "the page address contains an ID, so the test needs a real account to run against",
    unstable_selector:
      "some buttons are identified by their position or styling, which changes when the page " +
      "is redesigned, so the test may break for the wrong reason",
    missing_selector: "we could not tell which control was used, so the test has to guess",
    no_terminal_action:
      "the report does not end on a clear action, so there is nothing obvious to assert on",
    long_trace: "the report is long, so the test covers a lot of ground and may be slow or brittle",
    empty_trace: "nothing was captured for this report, so there is nothing to rebuild"
  };
  function fail(e) { return el("p", { class: "err", text: e && e.message ? e.message : String(e) }); }

  // The ambient privacy strip is static markup in <head>'s sibling chrome, not built here:
  // it never varies, so it should survive a JS failure and be readable to anything that can
  // read HTML.

  // ---- routing --------------------------------------------------------------------------
  // "Needs you" lands: what is waiting on a person comes before how things are trending.
  // Trends is the old overview, charts and all.
  var ROUTES = [
    { id: "needs", label: "Needs you", render: renderFrontPage },
    { id: "board", label: "Failures", render: renderBoard },
    { id: "trends", label: "Trends", render: renderOverview },
    { id: "setup", label: "Setup", render: renderSetup },
    { id: "agents", label: "Agents", render: renderAgents },
    { id: "governance", label: "Governance", render: renderGovernance }
  ];
  var current = "needs";

  var lastShapes = [];         // cached for the sidebar counts and the command palette
  var lastOverview = null;     // the `overview` block of the newest /shapes read
  var stageFilter = null;      // null = all stages

  // ---- role views ----------------------------------------------------------------------
  // A role is a front page, not an access level: every route and every piece of data stays
  // reachable from every role. The choice (and the app filter) is a preference kept in this
  // browser, like the technical-detail switch. All four roles share the "needs" route, which
  // opens the chosen role's page, so an old #/needs link keeps working.
  var ROLES = ["engineering", "support", "security", "leadership"];
  var ROLE_LABELS = { engineering: "Engineering", support: "Support", security: "Security",
                      leadership: "Leadership" };
  // Each role's page: (overview, shapes) -> a node, or a promise of one. A role with no entry
  // says so on its own page rather than showing another role's data.
  var ROLE_PAGES = { engineering: renderEngineering, support: renderSupport,
                     security: renderSecurity, leadership: renderLeadership };

  function currentRole() {
    var r = prefText("role", "engineering");
    return ROLES.indexOf(r) < 0 ? "engineering" : r;
  }
  function setRole(role) {
    if (ROLES.indexOf(role) < 0) return;
    setPref("role", role);
  }
  // null means every app.
  function appFilter() {
    var a = prefText("app", "");
    return a ? a : null;
  }
  function setAppFilter(id) {
    setPref("app", id ? String(id).slice(0, 200) : "");
  }

  // Where focus goes after a switch re-renders the page, so a keyboard user keeps their place.
  var pendingFocus = null;
  function restoreFocus(scope) {
    var want = pendingFocus;
    pendingFocus = null;
    if (!want) return;
    var all = scope.querySelectorAll(want.sel);
    for (var i = 0; i < all.length; i++) {
      if (all[i].getAttribute("data-key") === want.key) { all[i].focus(); return; }
    }
  }

  function chooseRole(role, where) {
    if (role === currentRole() && current === "needs" && !currentShapeId) return;
    setRole(role);
    if (where) pendingFocus = { sel: where, key: role };
    return go("needs");
  }
  // The buttons of the switch: one per role, the chosen one pressed. `cls` is the look: the
  // sidebar's row, or the pill bar at the top of a page on a narrow screen (where the sidebar
  // is hidden).
  function roleSwitch(cls) {
    var now = currentRole();
    return ROLES.map(function (role) {
      return el("button", { class: cls, "data-key": role, "data-role": role,
                            "aria-pressed": String(role === now), text: ROLE_LABELS[role],
                            onclick: function () { chooseRole(role, "." + cls); } });
    });
  }
  function renderRoleNav() {
    if (!roleNavEl.firstChild) {
      roleNavEl.appendChild(el("p", { class: "slabel", text: "View as" }));
      roleSwitch("snav").forEach(function (b) { roleNavEl.appendChild(b); });
    }
    var now = currentRole();
    var buttons = roleNavEl.querySelectorAll("button");
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].setAttribute("aria-pressed", String(buttons[i].getAttribute("data-role") === now));
    }
  }
  // The same switch at the top of a page, shown only where the sidebar is not.
  function roleBar() {
    return el("div", { class: "rolebar", role: "group", "aria-label": "View as" },
              roleSwitch("rolebtn"));
  }
  function routeLabel(route) {
    // The role's name lives under "View as"; the entry below it is its front page.
    return route.id === "needs" && currentRole() !== "engineering" ? "Front page" : route.label;
  }
  function rolePending(role) {
    return el("div", { class: "detail ny" }, [
      roleBar(),
      el("header", { class: "ny-top" }, [el("h1", { text: ROLE_LABELS[role] }),
                                         el("div", { class: "guide-slot" })]),
      el("div", { class: "ny-empty" }, [
        el("p", { text: "This front page is not part of this build yet. Your choice is kept." }),
        el("div", { class: "row-actions" }, [
          el("button", { class: "ghost", text: "Back to Engineering",
                         onclick: function () { chooseRole("engineering", ".rolebtn"); } })
        ])
      ])
    ]);
  }
  // ---- end of role views ----------------------------------------------------------------

  function renderNav() {
    renderRoleNav();
    clear(navEl);
    navEl.appendChild(el("p", { class: "slabel", text: "Console" }));
    ROUTES.forEach(function (r) {
      // Needs you and Setup carry live counts ("3", "2 of 4"); the hosted sample console has
      // no setup to count.
      var ct = r.id === "needs" ? { id: "needsct", text: needsCount() }
             : (r.id === "setup" && !DEMO
                ? { id: "setupct", text: lastSetup ? lastSetup.done + " of 4" : "" } : null);
      var b = ct
        ? el("button", { class: "snav", onclick: function () { go(r.id); } }, [
            el("span", { text: routeLabel(r) }),
            el("span", { class: "ct", id: ct.id, text: ct.text })
          ])
        : el("button", { class: "snav", text: routeLabel(r),
                         onclick: function () { go(r.id); } });
      if (r.id === current) b.setAttribute("aria-current", "page");
      navEl.appendChild(b);
    });
    // The guide's way back in: it can be hidden, and this reopens it.
    if (guideOn()) {
      navEl.appendChild(el("button", { class: "snav gnav", onclick: reopenGuide }, [
        el("span", { text: "Getting started" }),
        el("span", { class: "ct", text: guide.recorded ? "example"
                                                       : guideDoneCount(guide) + "/4" })
      ]));
    }
    renderStageNav();
  }

  // Stage filters live in the sidebar with live counts, so the pipeline is navigable without
  // the horizontal columns a board would need — and it still works at 200 shapes.
  function renderStageNav() {
    clear(stageNavEl);
    if (current !== "board" || !lastShapes.length) return;
    stageNavEl.appendChild(el("p", { class: "slabel", text: "Failures" }));

    var all = el("button", { class: "snav" + (stageFilter === null ? " on" : ""),
                             onclick: function () { stageFilter = null; renderBoard(); } }, [
      el("span", { class: "dot" }),
      el("span", { text: "All" }),
      el("span", { class: "ct", text: String(lastShapes.length) })
    ]);
    if (stageFilter === null) all.setAttribute("aria-current", "page");
    stageNavEl.appendChild(all);

    STAGES.forEach(function (stage) {
      var n = lastShapes.filter(function (s) { return s.stage === stage.id; }).length;
      if (!n) return;                       // an empty stage is not worth a permanent row
      var b = el("button", { class: "snav" + (stageFilter === stage.id ? " on" : ""),
                             onclick: function () { stageFilter = stage.id; renderBoard(); } }, [
        el("span", { class: "dot d-" + stage.id }),
        el("span", { text: tech ? stage.label : stage.plain }),
        el("span", { class: "ct", text: String(n) })
      ]);
      if (stageFilter === stage.id) b.setAttribute("aria-current", "page");
      stageNavEl.appendChild(b);
    });
  }

  // Breadcrumbs replace the old page-title guesswork: always says where you are, always offers
  // the way back.
  function renderCrumbs(trail) {
    clear(crumbsEl);
    (trail || []).forEach(function (part, i) {
      if (i) crumbsEl.appendChild(el("span", { class: "sep", text: "/" }));
      crumbsEl.appendChild(part.onclick
        ? el("button", { text: part.text, onclick: part.onclick })
        : el("span", { text: part.text }));
    });
  }

  var currentShapeId = null;   // set while a shape detail is open, so re-renders return to it

  // Whose turn it is to draw. Every page render waits on the host before it can mount, and
  // the answers come back in any order: a slow read for the page the person just left (a
  // cold Trends or Failures load, a role page) could land after the page they moved to and
  // mount over it. They clicked Governance, the sidebar and the crumbs said Governance, and
  // the page was the one they had left. So a render takes a ticket when it starts, for the
  // route it draws; a newer navigation or render retires every older ticket, and mount()
  // refuses a retired one. A render started for a route the person has already left (a save
  // that answers after they moved on) gets a ticket that was never current. The newest
  // navigation wins, on every page.
  var viewSeq = 0;
  function viewTicket(route) {
    if (route && route !== current) return -1;
    return ++viewSeq;
  }
  function stale(ticket) { return ticket !== viewSeq; }

  function go(id, opts) {
    // Keep the URL in step with the view unless we are already responding to a hash change.
    if (!(opts && opts.fromHash)) setHash("#/" + id);
    current = id;
    viewSeq++;   // whatever was still loading for the last page is now out of date
    currentShapeId = null;
    selectedRow = -1;
    if (id !== "setup") ciToken = null;   // shown once: leaving the page forgets it
    renderNav();
    syncChrome();
    if (!token) return renderGate();
    loadStatus();   // counts move as you work — refresh them on every navigation
    // The views that read /shapes keep the Needs-you count fresh; anywhere else, read it once.
    if (!lastOverview && ["needs", "board", "trends"].indexOf(id) < 0) {
      api("/shapes").then(function (d) { noteOverview(d.overview); }, function () {});
    }
    var route = ROUTES.filter(function (r) { return r.id === id; })[0] || ROUTES[0];
    renderCrumbs([{ text: routeLabel(route) }]);
    return route.render();
  }
  // `ticket` is the render's own, from viewTicket(): a retired one mounts nothing.
  function mount(node, ticket) {
    if (stale(ticket)) return;
    clear(viewEl);
    viewEl.appendChild(node);
    viewEl.scrollTop = 0;
    viewEl.setAttribute("aria-busy", "false");
    syncChrome();
    if (!node.hasAttribute("data-failure-page")) {
      pageShape = null; pageTrace = null; pageNext = null; selectTab = null;
    }
    guideFolded = false;   // a new page opens with the guide as the person left it
    attachGuide();
  }
  function mountLoading(node, ticket) {
    if (stale(ticket)) return;
    clear(viewEl);
    viewEl.appendChild(node);
    viewEl.setAttribute("aria-busy", "true");
    attachGuide();
  }

  // ---- token gate -----------------------------------------------------------------------
  function renderGate() {
    var input = el("input", { type: "password", placeholder: "admin bearer token",
                              autocomplete: "off", "aria-label": "admin bearer token" });
    function submit() {
      var v = input.value.trim();
      if (!v) return;
      token = v;
      sessionStorage.setItem("ss_token", v);
      loadStatus();
      guideReady = loadGuide().then(function () { renderNav(); attachGuide(); });
      go(current);
    }
    input.onkeydown = function (e) { if (e.key === "Enter") submit(); };
    mount(el("div", { class: "gate" }, [
      el("h1", { text: "Connect to your host" }),
      el("p", { text: "Paste the admin bearer token this host was started with " +
                      "(STEPSTITCH_ADMIN_TOKEN). It is kept in sessionStorage for this tab only " +
                      "and is never sent anywhere but your own host." }),
      el("div", { class: "field" }, [input, el("button", { class: "primary", text: "Connect",
                                                           onclick: submit })]),
      el("p", { class: "note", text: "No agent ever receives this credential. Agents get their " +
                                     "own scoped, revocable tokens from the Agents tab." })
    ]), viewTicket());
    input.focus();
  }
  document.getElementById("tokenbtn").onclick = function () {
    token = "";
    sessionStorage.removeItem("ss_token");
    document.getElementById("statusbar").textContent = "";
    renderGate();
  };

  // Technical detail: re-renders in place, so the operator sees the same screen re-worded
  // rather than being bounced back to the board.
  var techEl = document.getElementById("techtoggle");
  techEl.checked = tech;
  techEl.onchange = function () {
    tech = techEl.checked;
    setPref("tech", tech);
    syncChrome();
    if (DEMO) showDemoBanner();   // the banner speaks in the operator's chosen register
    if (currentShapeId) openShape(currentShapeId); else go(current);
  };

  var searchEl = document.getElementById("search");
  var searchTimer = null;
  searchEl.oninput = function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () {
      query = searchEl.value.trim().toLowerCase();
      if (current === "board" && !currentShapeId) renderBoard();
    }, 160);
  };

  // Search opens the palette rather than living inline; the flow legend swaps register with
  // the toggle rather than being rewritten.
  function syncChrome() {
    document.getElementById("searchbtn").hidden = (current !== "board" || !!currentShapeId);
    document.getElementById("flow-tech").hidden = !tech;
    document.getElementById("flow-plain").hidden = tech;
  }

  // browser_available is null while the host is still looking for the test browser (the
  // first look can take many seconds, so the host answers without waiting). That is
  // "checking", never "missing": ask again every 2 s, at most 15 times, until it is known.
  var statusRepolls = 0;
  var statusTimer = null;
  function repollWhileChecking(s) {
    if (s && s.browser_available === null && statusRepolls < 15 && !statusTimer) {
      statusRepolls += 1;
      statusTimer = setTimeout(function () { statusTimer = null; loadStatus(true); }, 2000);
    } else if (s && s.browser_available !== null) {
      statusRepolls = 0;
    }
  }

  // `repoll` is the bounded browser re-check: it refreshes the status only, not the setup
  // count, which nothing about the browser changes.
  async function loadStatus(repoll) {
    var bar = document.getElementById("statusbar");
    if (!repoll) loadSetupCount();
    try {
      var s = await adminApi("/status");
      lastStatus = s;
      repollWhileChecking(s);
      var line = document.getElementById("setupbrowser");
      if (line) line.textContent = browserLine(s);
      clear(bar);
      [["traces", s.traces], ["agents", s.agents_active + "/" + s.agents_total]]
        .forEach(function (pair, i) {
          if (i) bar.appendChild(document.createTextNode(" · "));
          bar.appendChild(document.createTextNode(pair[0] + " "));
          bar.appendChild(el("b", { text: String(pair[1]) }));
        });
    } catch (e) { clear(bar); }
  }

  // ---- command palette ---------------------------------------------------------------------
  // ⌘K over every failure plus the destinations. In a keyboard-first tool this replaces an
  // always-on search field: it costs no chrome and reaches more than a filter box would.
  var paletteOpen = false;

  function openPalette() {
    if (paletteOpen) return;
    paletteOpen = true;
    var input = el("input", { type: "text", placeholder: "Search failures, or jump to…",
                              "aria-label": "Command palette" });
    var results = el("div", { class: "presults" });
    var scrim = el("div", { class: "scrim" }, [
      el("div", { class: "palette", role: "dialog", "aria-modal": "true" }, [input, results])
    ]);
    var items = [], cursor = 0;

    function actions() {
      var out = ROUTES.filter(function (r) { return r.id !== current; }).map(function (r) {
        return { label: "Go to " + r.label, hint: "Section", run: function () { go(r.id); } };
      });
      out.push({ label: (tech ? "Hide" : "Show") + " technical detail", hint: "View",
                 run: function () { techEl.checked = !tech; techEl.onchange(); } });
      return out;
    }

    function draw() {
      var q = input.value.trim().toLowerCase();
      items = [];
      lastShapes.forEach(function (s) {
        var hay = [s.plain_summary, (s.fingerprint || {}).route, s.stage_label]
          .filter(Boolean).join(" ").toLowerCase();
        if (!q || hay.indexOf(q) >= 0) {
          items.push({ label: headlineFor(s), hint: stageLabelFor(s),
                       fp: s.fingerprint, run: function () { openShape(s.shape_id); } });
        }
      });
      actions().forEach(function (a) {
        if (!q || a.label.toLowerCase().indexOf(q) >= 0) items.push(a);
      });
      items = items.slice(0, 40);
      if (cursor >= items.length) cursor = Math.max(0, items.length - 1);

      clear(results);
      if (!items.length) {
        results.appendChild(el("div", { class: "pempty", text: "Nothing matches “" +
          input.value + "”." }));
        return;
      }
      items.forEach(function (it, i) {
        var b = el("button", { class: "pitem" + (i === cursor ? " on" : ""),
                               onclick: function () { closePalette(); it.run(); } }, [
          it.fp ? glyph(it.fp, 16) : el("span", { class: "ps", text: "→" }),
          el("span", { text: it.label }),
          el("span", { class: "pk", text: it.hint || "" })
        ]);
        b.onmousemove = function () {
          if (cursor === i) return;
          cursor = i; draw();
        };
        results.appendChild(b);
      });
    }

    input.oninput = function () { cursor = 0; draw(); };
    scrim.onclick = function (e) { if (e.target === scrim) closePalette(); };
    scrim.onkeydown = function (e) {
      if (e.key === "Escape") { e.preventDefault(); closePalette(); }
      else if (e.key === "ArrowDown" || (e.key === "n" && e.ctrlKey)) {
        e.preventDefault(); cursor = Math.min(cursor + 1, items.length - 1); draw();
        var on = results.querySelector(".pitem.on"); if (on) on.scrollIntoView({ block: "nearest" });
      } else if (e.key === "ArrowUp" || (e.key === "p" && e.ctrlKey)) {
        e.preventDefault(); cursor = Math.max(cursor - 1, 0); draw();
        var up = results.querySelector(".pitem.on"); if (up) up.scrollIntoView({ block: "nearest" });
      } else if (e.key === "Enter" && items[cursor]) {
        e.preventDefault(); var run = items[cursor].run; closePalette(); run();
      }
    };
    document.body.appendChild(scrim);
    window.__ssPalette = scrim;
    draw();
    input.focus();
  }
  function closePalette() {
    paletteOpen = false;
    if (window.__ssPalette && window.__ssPalette.parentNode) {
      window.__ssPalette.parentNode.removeChild(window.__ssPalette);
    }
    window.__ssPalette = null;
  }
  function stageLabelFor(shape) {
    var st = STAGES.filter(function (s) { return s.id === shape.stage; })[0];
    return st ? (tech ? st.label : st.plain) : "";
  }

  // ---- keyboard ------------------------------------------------------------------------------
  function moveSelection(delta) {
    if (!rowShapes.length) return;
    selectedRow = Math.max(0, Math.min(rowShapes.length - 1, selectedRow + delta));
    var rows = viewEl.querySelectorAll(".row");
    Array.prototype.forEach.call(rows, function (r) { r.classList.remove("sel"); });
    var target = viewEl.querySelector('.row[data-idx="' + selectedRow + '"]');
    if (target) { target.classList.add("sel"); target.scrollIntoView({ block: "nearest" }); }
  }

  document.addEventListener("keydown", function (e) {
    var mod = e.metaKey || e.ctrlKey;
    if (mod && (e.key === "k" || e.key === "K")) {
      e.preventDefault();
      return paletteOpen ? closePalette() : openPalette();
    }
    if (paletteOpen) return;                       // the palette owns its own keys
    var t = e.target;
    if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;

    if (e.key === "/") { e.preventDefault(); return openPalette(); }
    if (e.key === "Escape" && currentShapeId) { e.preventDefault(); return renderBoard(); }
    if (current !== "board" || currentShapeId) return;
    if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); moveSelection(selectedRow < 0 ? 0 : 1); }
    else if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); moveSelection(-1); }
    else if (e.key === "Enter" && rowShapes[selectedRow]) {
      e.preventDefault(); openShape(rowShapes[selectedRow].shape_id);
    }
  });
  document.getElementById("searchbtn").onclick = openPalette;

  // "today" / "yesterday" / "3 days ago" — dates mean nothing at a glance.
  function relativeDay(iso) {
    if (!iso) return "";
    var then = new Date(String(iso).replace(" ", "T"));
    if (isNaN(then.getTime())) return "";
    var days = Math.floor((Date.now() - then.getTime()) / 86400000);
    if (days <= 0) return "today";
    if (days === 1) return "yesterday";
    if (days < 30) return days + " days ago";
    return then.toISOString().slice(0, 10);
  }

  // ---- StepStitch Local: connect your app -------------------------------------------------
  // In local mode the host generates the ingest credential, so the console can hand over a
  // ready-to-paste snippet. The developer never copies a token out of a terminal — the same
  // pairing idea as the dashboard's #ss= link, applied to the SDK side.
  var CONNECT_KITS = [
    { id: "next", label: "Next.js",
      code: function (t, origin) {
        return "// app/providers.tsx: a client component\n" +
          "\"use client\";\n" +
          "import { StepStitchTracker, mountReporter } from \"@stepstitch/tracker\";\n\n" +
          "const tracker = new StepStitchTracker({\n" +
          "  ingestEndpoint: \"/api/stepstitch\",   // your route, below\n" +
          "  appId: \"my-app\",\n" +
          "});\n" +
          "tracker.grantConsent(\"v1\");            // capture is OFF until this call\n" +
          "mountReporter({ tracker });            // the \"Report a problem\" control\n\n" +
          "// app/api/stepstitch/route.ts: the token stays on the server\n" +
          "export async function POST(req: Request) {\n" +
          "  return fetch(\"" + origin + "/api/stepstitch/v1/session\", {\n" +
          "    method: \"POST\",\n" +
          "    headers: {\n" +
          "      \"Content-Type\": \"application/json\",\n" +
          "      Authorization: `Bearer ${process.env.STEPSTITCH_INGEST_TOKEN}`,\n" +
          "    },\n" +
          "    body: await req.text(),\n" +
          "  });\n" +
          "}\n\n" +
          "# .env.local\n" +
          "STEPSTITCH_INGEST_TOKEN=" + t + "\n";
      } },
    { id: "express", label: "Express",
      code: function (t, origin) {
        return "// server.js: a proxy, so the browser never holds the token\n" +
          "app.post(\"/api/stepstitch\", express.json(), async (req, res) => {\n" +
          "  const r = await fetch(\"" + origin + "/api/stepstitch/v1/session\", {\n" +
          "    method: \"POST\",\n" +
          "    headers: {\n" +
          "      \"Content-Type\": \"application/json\",\n" +
          "      Authorization: `Bearer ${process.env.STEPSTITCH_INGEST_TOKEN}`,\n" +
          "    },\n" +
          "    body: JSON.stringify(req.body),\n" +
          "  });\n" +
          "  res.status(r.status).send(await r.text());\n" +
          "});\n\n" +
          "# .env\n" +
          "STEPSTITCH_INGEST_TOKEN=" + t + "\n";
      } },
    { id: "browser", label: "Browser only",
      code: function (t, origin) {
        return "// Local evaluation only: this puts the token in the page. For anything\n" +
          "// shared or deployed, proxy through your server (see the other tabs).\n" +
          "import { StepStitchTracker } from \"@stepstitch/tracker\";\n\n" +
          "const tracker = new StepStitchTracker({\n" +
          "  ingestEndpoint: \"" + origin + "/api/stepstitch/v1/session\",\n" +
          "  appId: \"my-app\",\n" +
          "  headers: { Authorization: \"Bearer " + t + "\" },\n" +
          "});\n" +
          "tracker.grantConsent(\"v1\");\n\n" +
          "// Report an API failure your app already caught:\n" +
          "// tracker.recordApiError({ route: \"/orders/:id\", status: 500 });\n" +
          "// Then submit when the user asks you to:\n" +
          "// await tracker.submitTrace({ explanation: userText });\n";
      } },
  ];

  // ---- setup (screen E) -------------------------------------------------------------------
  // Four numbered steps, in the order each one depends on the one before. Every step's state
  // comes from GET /admin/setup, which the host derives from what it actually holds, so the
  // page can never claim something that is not true. The fields write through the existing
  // PUT /admin/config/repro, and the CI token is an ordinary verify-scoped agent token.
  var SETUP_STEPS = {
    capture: { title: "Capture bugs from your app" },
    tests: { title: "Run tests against your app" },
    ci: { title: "Verify fixes in your CI" },
    agent: { title: "Connect your coding agent" }
  };
  var SETUP_ORDER = ["capture", "tests", "ci", "agent"];
  var lastSetup = null;       // GET /admin/setup, for the sidebar count
  var setupNotes = {};        // step id -> { tone, text }, from a check on this page
  var setupKit = null;        // the framework tab picked on step 1
  var setupExpanded = false;  // "Change a setting" once every step is done
  var ciToken = null;         // shown once, in memory only, until you leave the page

  // The sidebar count. The hosted sample console has no setup to count.
  function loadSetupCount() {
    // The Setup page reads it itself, so opening it costs one read, not two.
    if (DEMO || !token || current === "setup") return;
    adminApi("/setup").then(function (s) {
      lastSetup = s;
      var ct = document.getElementById("setupct");
      if (ct) ct.textContent = s.done + " of 4";
    }, function () { /* the page itself says what went wrong */ });
  }

  // Blockers in plain words. The sentences live in one table on the host (GET
  // /admin/blockers), shared with the agent packet and the CLI; this page never keeps a copy.
  var blockerTable = null;
  var blockersLoading = null;
  function loadBlockers() {
    if (DEMO) return Promise.resolve({});   // no blockers to explain in the recorded example
    if (blockerTable) return Promise.resolve(blockerTable);
    if (!blockersLoading) {
      blockersLoading = adminApi("/blockers").then(function (r) {
        blockerTable = r.blockers || {};
        return blockerTable;
      }, function () { blockersLoading = null; return {}; });
    }
    return blockersLoading;
  }
  // A readiness item -> { id, sentence, names: [...], field }. The words are the host's:
  // /execution puts blockers.explain() on each blocker (`explained`), so the failure page,
  // the Setup page, the agent packet and the CLI say the same thing. An item without it (a
  // run's own refusal) falls back to the table's sentence, with no inline fix.
  function explainBlocker(item) {
    var b = item || {};
    var words = b.explained;
    if (words && words.sentence) {
      return { id: b.id, sentence: words.sentence, names: words.names || [],
               field: words.field || null };
    }
    var entry = (blockerTable || {})[b.id] || null;
    return { id: b.id, field: null, names: [],
             sentence: entry && entry.sentence ? entry.sentence
                                               : "This test needs one setting before it can run." };
  }

  // Read, merge and write the project's reproduction settings. The host validates and
  // refuses anything credential-shaped; its reason is shown as it is.
  function mergeRepro(cfg, patch) {
    var out = JSON.parse(JSON.stringify(cfg || {}));
    if (patch.base_url) out.base_url = patch.base_url;
    if (patch.route_params) {
      out.route_params = Object.assign({}, out.route_params || {}, patch.route_params);
    }
    if (patch.by_selector) {
      out.input_values = out.input_values || {};
      out.input_values.by_selector = Object.assign({}, out.input_values.by_selector || {},
                                                   patch.by_selector);
    }
    if (patch.fixture) out.auth = Object.assign({}, out.auth || {}, { fixture: patch.fixture });
    return out;
  }
  async function saveRepro(patch) {
    var now = await callHost(ADMIN, "/config/repro");
    return callHost(ADMIN, "/config/repro", jsonPut({ config: mergeRepro(now.config, patch) }));
  }

  // The inline fix for one blocker: the fields that answer it, and (unless the page saves
  // several at once) a Save button that writes through PUT /admin/config/repro.
  // -> an Element with .patch() returning what it would write, or null when nothing can be
  // fixed on the spot.
  function blockerField(explained, opts) {
    var o = opts || {};
    var cfg = o.config || {};
    var inputs = [];
    function row(label, input, hint) {
      return el("label", { class: "sp-field" }, [
        el("span", { class: "sp-lab", text: label }), input,
        hint ? el("span", { class: "sp-hint", text: hint }) : null
      ]);
    }
    function input(attrs) {
      var i = el("input", Object.assign({ type: "text", autocomplete: "off",
                                          spellcheck: "false" }, attrs));
      inputs.push(i);
      return i;
    }
    var rows = [];
    var field = explained && explained.field;
    if (field === "base_url") {
      var url = input({ type: "url", name: "base_url", value: o.value || cfg.base_url || "",
                        placeholder: "http://localhost:3000" });
      rows.push(row(o.label || "Where your app runs", url));
    } else if (field === "route_params") {
      var names = (explained.names || []).length ? explained.names : ["id"];
      names.forEach(function (n) {
        var v = input({ name: "route:" + n, value: (cfg.route_params || {})[n] || "",
                        placeholder: "1001" });
        rows.push(row(n === "id" ? "An id for pages with an id in their address"
                                 : "A value for :" + n + " in the address", v,
                      "Use a test record, never a real customer's."));
      });
    } else if (field === "input_values") {
      (explained.names || []).forEach(function (sel) {
        var v = input({ name: "input:" + sel, placeholder: "a made-up value",
                        value: ((cfg.input_values || {}).by_selector || {})[sel] || "" });
        rows.push(row("A test value for " + sel, v, "Made up. Never a real password."));
      });
    } else if (field === "auth") {
      var fx = input({ name: "fixture", value: (cfg.auth || {}).fixture || "",
                       placeholder: "tests/auth.setup.ts" });
      rows.push(row("The file that signs in for tests", fx,
                    "A Playwright setup file. Names only: keep passwords in your CI secrets."));
    }
    if (!rows.length) return null;

    var node = el("div", { class: "sp-fields" }, rows);
    node.patch = function () {
      var p = {};
      inputs.forEach(function (i) {
        var v = i.value.trim();
        if (!v) return;
        var name = i.getAttribute("name");
        if (name === "base_url") p.base_url = v;
        else if (name === "fixture") p.fixture = v;
        else if (name.indexOf("route:") === 0) {
          p.route_params = p.route_params || {};
          p.route_params[name.slice(6)] = v;
        } else if (name.indexOf("input:") === 0) {
          p.by_selector = p.by_selector || {};
          p.by_selector[name.slice(6)] = v;
        }
      });
      return p;
    };
    if (o.bare) return node;

    var out = el("p", { class: "out", role: "status" });
    var save = el("button", { class: "primary", text: "Save" });
    save.onclick = async function () {
      var p = node.patch();
      if (!Object.keys(p).length) {
        out.className = "out warn"; out.textContent = "Fill it in first.";
        return;
      }
      save.disabled = true; save.textContent = "Saving…";
      try {
        await saveRepro(p);
        out.className = "out ok"; out.textContent = "Saved.";
        if (o.onSaved) o.onSaved();
      } catch (e) {
        out.className = "out bad"; out.textContent = e && e.message ? e.message : String(e);
      }
      save.disabled = false; save.textContent = "Save";
    };
    node.appendChild(el("div", { class: "row-actions" }, [save]));
    node.appendChild(out);
    return node;
  }

  // The app's name for the title: the newest captured report says which app it came from.
  function setupAppName(state) {
    var n = (state.setup.newest || {}).app_id;
    return n ? String(n) : "your app";
  }
  function agentLabel(name) {
    var n = String(name || "").toLowerCase();
    if (n.indexOf("claude") === 0) return "Claude Code";
    if (n.indexOf("codex") === 0) return "Codex";
    if (n.indexOf("gemini") === 0) return "Gemini CLI";
    return name ? String(name) : "Your agent";
  }
  // The host this page talks to, as CI must call it (the workflow adds the API path).
  function hostBase() { return location.origin + ROOT; }

  async function loadSetupData() {
    var results = await Promise.all([
      adminApi("/setup"),
      adminApi("/config/repro").catch(function () { return {}; }),
      adminApi("/agents").catch(function () { return { agents: [] }; }),
      lastStatus ? Promise.resolve(lastStatus)
                 : adminApi("/status").catch(function () { return {}; }),
      loadBlockers()
    ]);
    var setup = results[0];
    lastSetup = setup;
    var state = { setup: setup, repro: results[1] || {}, agents: results[2].agents || [],
                  status: results[3] || {}, execution: {} };
    var newest = setup.newest;
    if (newest && newest.trace_id) {
      state.execution = await adminApi("/session/" + newest.trace_id + "/execution")
        .catch(function () { return {}; });
    }
    return state;
  }

  async function renderSetup(state) {
    renderCrumbs([{ text: "Setup" }]);
    var ticket = viewTicket("setup");
    if (DEMO) return mount(setupSample(), ticket);
    if (current !== "setup" || currentShapeId) return;     // the person moved on
    if (!state) {
      mountLoading(skeleton("detail"), ticket);
      try { state = await loadSetupData(); } catch (e) { return mount(fail(e), ticket); }
      if (current !== "setup" || currentShapeId || stale(ticket)) return;   // the person moved on
    }
    var ct = document.getElementById("setupct");
    if (ct) ct.textContent = state.setup.done + " of 4";
    var keep = viewEl.scrollTop;
    mount(setupPage(state), ticket);
    if (keep) viewEl.scrollTop = keep;
  }

  // The hosted sample console is read-only and has nothing of yours to set up.
  function setupSample() {
    var command = "npx stepstitch start";
    return el("div", { class: "detail sp" }, [
      el("h1", { text: "Set up StepStitch with your app" }),
      el("div", { class: "guide-slot" }),
      el("p", { class: "sp-lede", text: "Setup is for your own install. This sample console " +
        "is read-only, so there is nothing here to connect." }),
      el("p", { class: "sp-lede", text: "Run StepStitch on your machine, then open Setup there:" }),
      el("div", { class: "cmd" }, [
        el("code", {}, [el("span", { class: "prompt", "aria-hidden": "true", text: "$ " }),
                        document.createTextNode(command)]),
        copyBtn(function () { return command; }, "Copy")
      ]),
      el("p", { class: "note", text: "Want to see the whole loop first? Run npx stepstitch " +
        "start --demo for a small bank app with a real bug." })
    ]);
  }

  // One step: number, title, status chip, one line, and (while it matters) its controls.
  function setupStep(n, id, step, chip, line, body, isCurrent) {
    return el("li", { class: "sp-step" + (step.done ? " d" : "") + (isCurrent ? " c" : ""),
                      "aria-current": isCurrent ? "step" : null }, [
      el("span", { class: "sp-num", "aria-hidden": "true", text: step.done ? "✓" : String(n) }),
      el("div", { class: "sp-main" }, [
        el("div", { class: "sp-top" }, [
          el("h2", { text: SETUP_STEPS[id].title }),
          chip ? el("span", { class: "pill " + chip[0], text: chip[1] }) : null
        ]),
        line ? el("p", { class: "sp-line", text: line }) : null
      ].concat(body || []))
    ]);
  }
  function stepNote(id) {
    var said = setupNotes[id];
    return said ? el("p", { class: "out " + said.tone, role: "status", text: said.text }) : null;
  }
  // A check: read the host's answer again, then say what changed, in words.
  async function recheck(id, button, notYet) {
    button.disabled = true;
    button.textContent = "Checking…";
    var state;
    try { state = await loadSetupData(); }
    catch (e) {
      setupNotes[id] = { tone: "bad", text: e && e.message ? e.message : String(e) };
      return renderSetup();
    }
    var step = state.setup.steps.filter(function (s) { return s.id === id; })[0] || {};
    setupNotes[id] = step.done ? null : { tone: "warn", text: notYet };
    renderSetup(state);
  }
  async function adminDownload(path, name, button) {
    quick(button, async function () {
      var res = await fetch(ADMIN + path, { headers: hdr() });
      if (!res.ok) throw new Error("The host answered " + res.status + ".");
      saveBlob(await res.blob(), filenameFrom(res.headers.get("Content-Disposition")) || name);
    }, "Downloaded");
  }

  function setupPage(state) {
    var setup = state.setup;
    var steps = {};
    (setup.steps || []).forEach(function (s) { steps[s.id] = s; });
    SETUP_ORDER.forEach(function (id) { steps[id] = steps[id] || { id: id, done: false }; });
    var cur = SETUP_ORDER.filter(function (id) { return !steps[id].done; })[0] || null;
    var allDone = !cur;
    var app = setupAppName(state);
    var s = state.status || {};
    var local = !!s.local_mode;

    var root = el("div", { class: "detail sp" }, [
      el("h1", { text: "Set up StepStitch with " + app }),
      el("div", { class: "guide-slot" }),
      el("p", { class: "sp-lede",
                text: setup.done + " of 4 done. Each step is checked live against this host." })
    ]);

    // Everything done: one line per step, and the controls one click away.
    if (allDone && !setupExpanded) {
      root.appendChild(el("ol", { class: "sp-summary" }, SETUP_ORDER.map(function (id) {
        return el("li", {}, [
          el("span", { class: "sp-num", "aria-hidden": "true", text: "✓" }),
          el("b", { text: SETUP_STEPS[id].title }),
          el("span", { text: id === "agent" ? agentDoneLine(state) : steps[id].detail || "" })
        ]);
      })));
      root.appendChild(el("button", { class: "link", text: "Change a setting",
        onclick: function () { setupExpanded = true; renderSetup(state); } }));
      if (tech) root.appendChild(setupTechnical(state));
      return root;
    }

    var list = el("ol", { class: "sp-steps" }, [
      captureStep(state, steps.capture, cur === "capture", local),
      testsStep(state, steps.tests, cur === "tests", local, app),
      ciStep(state, steps.ci, cur === "ci", local),
      agentStep(state, steps.agent)
    ]);
    root.appendChild(list);
    if (allDone) {
      root.appendChild(el("button", { class: "link", text: "Show the summary",
        onclick: function () { setupExpanded = false; renderSetup(state); } }));
    }
    if (tech) root.appendChild(setupTechnical(state));
    return root;
  }

  function captureStep(state, step, isCurrent, local) {
    var s = state.status || {};
    var t = s.local_ingest_token || "";
    var origin = location.origin;
    var kit = setupKit || CONNECT_KITS[0];
    var base = hostBase();
    var hostFlag = base === "http://localhost:8000" ? "" : " --host " + base;
    var command = "npx stepstitch init --framework " + kit.id + hostFlag;

    var tabs = el("div", { class: "sp-tabs", role: "group", "aria-label": "Your framework" });
    CONNECT_KITS.forEach(function (k) {
      tabs.appendChild(el("button", { class: "seg" + (k.id === kit.id ? " on" : ""),
        text: k.label, "aria-pressed": k.id === kit.id ? "true" : "false",
        onclick: function () { setupKit = k; renderSetup(state); } }));
    });
    var check = el("button", { class: isCurrent ? "primary" : "ghost", text: "Check for a report" });
    check.onclick = function () {
      recheck("capture", check, "No report from your app yet. Run the command, trigger the " +
                                "bug, and report it from the app. Then check again.");
    };
    var body = [
      tabs,
      el("div", { class: "cmd" }, [
        el("code", {}, [el("span", { class: "prompt", "aria-hidden": "true", text: "$ " }),
                        document.createTextNode(command)]),
        copyBtn(function () { return command; }, "Copy")
      ]),
      el("p", { class: "sp-hint", text: kit.id === "browser"
        ? "Run it in your app's folder. It adds the tracker to the page. For trying it out " +
          "locally: anything shared should use a server route."
        : "Run it in your app's folder. It adds the tracker and a small server route that " +
          "keeps the credential out of the browser." }),
      t ? el("div", { class: "sp-env" }, [
        el("p", { class: "sp-lab", text: "Then put this in your app server's environment, " +
                                         "for example its .env file:" }),
        el("div", { class: "cmd" }, [
          el("code", { text: "STEPSTITCH_INGEST_TOKEN=" + t }),
          copyBtn(function () { return "STEPSTITCH_INGEST_TOKEN=" + t; }, "Copy")
        ])
      ]) : null,
      el("details", { class: "why" }, [
        el("summary", { text: "Or add it by hand" }),
        el("pre", { class: "code", text: kit.code(t, origin) }),
        el("div", { class: "row-actions" }, [
          copyBtn(function () { return kit.code(t, origin); }, "Copy the code")
        ]),
        el("p", { class: "note", text: t
          ? "The code already carries this host's ingest credential."
          : "Set STEPSTITCH_INGEST_TOKEN in your app's server to the ingest token this host " +
            "was started with." })
      ]),
      el("div", { class: "row-actions" }, [check]),
      stepNote("capture"),
      el("p", { class: "note", text: "StepStitch records structure only: no screens, no typed " +
        "values, no page text. Capture stays off until your app turns it on." })
    ];
    if (s.strict_schema && s.strict_allowlists_configured === false) {
      body.unshift(el("p", { class: "out warn", text: "This privacy profile refuses every " +
        "report until you list the allowed test ids and page addresses in Governance." }));
    }
    var chip = step.done ? ["ok", "Done"] : ["", "Not set up"];
    return setupStep(1, "capture", step, chip, step.done ? step.detail : null,
                     step.done ? [] : body, isCurrent);
  }

  function testsStep(state, step, isCurrent, local, app) {
    var repro = state.repro || {};
    var cfg = repro.config || {};
    var ex = state.execution || {};
    var captured = !!state.setup.newest;
    var blockers = ex.blockers || [];
    var explained = blockers.map(explainBlocker);
    var routeB = explained.filter(function (x) { return x.field === "route_params"; })[0];
    var inputB = explained.filter(function (x) { return x.field === "input_values"; })[0];

    var url = blockerField({ field: "base_url" }, {
      bare: true, config: cfg, value: cfg.base_url || repro.env_base_url || "",
      label: "Tests need to know where " + app + " runs." });
    // The id field only when the newest capture's address really has a changing part.
    var templated = (ex.readiness || []).some(function (i) { return i.id === "route_params"; });
    var names = (routeB ? routeB.names : []).slice();
    if (templated) {
      Object.keys(cfg.route_params || {}).forEach(function (k) {
        if (names.indexOf(k) < 0) names.push(k);
      });
    }
    var ids = templated
      ? blockerField({ field: "route_params", names: names }, { bare: true, config: cfg })
      : null;
    var forms = inputB ? blockerField(inputB, { bare: true, config: cfg }) : null;
    var signIn = blockerField({ field: "auth" }, { bare: true, config: cfg });
    var hasFixture = !!(cfg.auth && cfg.auth.fixture);
    signIn.hidden = !hasFixture;
    var signInLink = el("button", { class: "link", text: "Sign-in for tests (optional)",
                                    "aria-expanded": hasFixture ? "true" : "false" });
    signInLink.onclick = function () {
      signIn.hidden = !signIn.hidden;
      signInLink.setAttribute("aria-expanded", signIn.hidden ? "false" : "true");
    };

    var actId = local ? "setup-test" : "setup-save";
    var save = el("button", { class: isCurrent ? "primary" : "ghost", "data-act": actId,
                              text: busy === actId ? BUSY_TEXT[actId] : "Save and test it",
                              disabled: !!busy });
    save.onclick = function () {
      var patch = {};
      [url, ids, forms, signIn].forEach(function (f) {
        if (!f) return;
        var p = f.patch();
        Object.keys(p).forEach(function (k) {
          patch[k] = typeof p[k] === "object" ? Object.assign(patch[k] || {}, p[k]) : p[k];
        });
      });
      perform(actId, function () { return saveAndTest(patch, state, local); });
    };

    var body = [url, ids, forms, signInLink, signIn];
    if (local) {
      body.push(el("p", { class: "sp-hint", id: "setupbrowser", text: browserLine(s0()) }));
    }
    body.push(el("div", { class: "row-actions" }, [save]));
    if (!local) {
      body.push(el("p", { class: "note", text: "This host does not run tests itself. Saving " +
        "here sets up the test your CI runs in step 3." }));
    }
    // Done: the settings fold away, one click from changing them.
    if (step.done) {
      body = [el("details", { class: "why sp-change" },
                 [el("summary", { text: "Change these settings" })].concat(body))];
    }
    var said = (lastAct === "setup-test" || lastAct === "setup-save") && outcome[lastAct];
    if (said) body.push(el("p", { class: "out " + said.tone, role: "status", text: said.text }));

    var chip, line;
    if (step.done) { chip = ["ok", "Done"]; line = step.detail; }
    else if (!captured) { chip = ["", "Not set up"]; line = "Capture a failure first. You can " +
                                                           "fill these in now."; }
    else {
      var n = Math.max(1, blockers.length);
      chip = ["warn", n === 1 ? "Needs 1 thing" : "Needs " + n + " things"];
      line = step.detail;
    }
    return setupStep(2, "tests", step, chip, line, body, isCurrent);
  }
  function s0() { return lastStatus || {}; }
  // The test browser, in words. null means the host is still looking: checking, not missing.
  // Once the re-poll budget is spent it is "could not tell", which is still not "missing".
  function browserLine(s) {
    if (s.browser_available === null || s.browser_available === undefined) {
      return statusRepolls >= 15
        ? "Could not tell whether the test browser is installed. Testing will say if it is missing."
        : "Checking for the test browser on this machine…";
    }
    if (s.browser_available === false) {
      var b = (blockerTable || {}).browser;
      return (b && b.sentence ? b.sentence + " " : "") +
             "Run npx playwright install chromium in a terminal, once.";
    }
    return "The test browser is installed on this machine.";
  }

  // Save, then test the newest captured failure: 5 runs plus the hidden check, on this
  // machine. A failure that already has its red result keeps it; the page never overwrites
  // red evidence, which is what judges a fix later.
  async function saveAndTest(patch, state, local) {
    if (Object.keys(patch).length) await saveRepro(patch);
    var newest = state.setup.newest;
    if (!local) {
      return { tone: "ok", text: "Saved. This host does not run tests, so the test runs in " +
                                 "your CI. Set that up in step 3." };
    }
    if (!newest) {
      return { tone: "ok", text: "Saved. Capture a failure from your app, then test it here." };
    }
    var ex = await adminApi("/session/" + newest.trace_id + "/execution")
      .catch(function () { return {}; });
    var r = ex.referee;
    if (r && unanimousRed(r)) {
      return { tone: "ok", text: "Saved. The newest failure already has its test result: " +
                                 "failed " + r.red_failures + " of " + r.red_runs + " runs." };
    }
    if ((ex.blockers || []).length) {
      return { tone: "warn", text: "Saved. " + explainBlocker(ex.blockers[0]).sentence };
    }
    var res = await callHost(ADMIN, "/session/" + newest.trace_id + "/freeze",
                             jsonPost({ runs: MIN_RED_RUNS, timeout_seconds: 120 }));
    var said = freezeWords(res);
    return { tone: said.tone, text: "Saved. " + said.text };
  }

  function ciStep(state, step, isCurrent, local) {
    var download = el("button", { class: isCurrent && !ciToken ? "primary" : "ghost",
                                  text: "Download stepstitch-repro.yml" });
    download.onclick = function () {
      adminDownload("/setup/ci-workflow", "stepstitch-repro.yml", download);
    };
    var create = el("button", { class: "ghost", text: "Create a CI token",
                                disabled: !!ciToken });
    var check = el("button", { class: isCurrent && ciToken ? "primary" : "ghost",
                               text: "Check for a CI report" });
    check.onclick = function () {
      recheck("ci", check, "No CI report yet. Run the workflow once, then check again.");
    };
    create.onclick = async function () {
      create.disabled = true;
      try {
        var r = await callHost(ADMIN, "/agents", jsonPost({ name: "CI verification",
                                                            scope: "verify" }));
        ciToken = r.token;
        setupNotes.ci = null;
        renderSetup(state);
      } catch (e) {
        e = registerError(e);
        setupNotes.ci = { tone: "bad", text: e && e.message ? e.message : String(e) };
        renderSetup(state);
      }
    };
    var body = [
      el("p", { class: "sp-text", text: "Your pipeline runs the test before and after each fix " +
        "and reports back. It gets its own token that can only report results." }),
      el("div", { class: "row-actions" }, [download, create, check])
    ];
    if (ciToken) {
      var base = hostBase();
      body.push(el("div", { class: "sp-secrets", role: "group",
                            "aria-label": "Repository secrets" }, [
        el("div", { class: "sp-secret" }, [
          el("b", { text: "STEPSTITCH_BASE_URL" }),
          el("code", { text: base }),
          copyBtn(function () { return base; }, "Copy")
        ]),
        el("div", { class: "sp-secret" }, [
          el("b", { text: "STEPSTITCH_VERIFY_TOKEN" }),
          el("code", { text: ciToken }),
          copyBtn(function () { return ciToken; }, "Copy")
        ]),
        el("p", { class: "sp-hint", text: "The token is shown once. Copy it now: this host " +
          "keeps only a hash of it." })
      ]));
      if (local) {
        body.push(el("p", { class: "out warn", text: "This host runs on this machine, so a " +
          "hosted CI runner cannot reach it. Use an address your CI can reach." }));
      }
    }
    body.push(el("p", { class: "note",
      text: "Then add two repository secrets: STEPSTITCH_BASE_URL and STEPSTITCH_VERIFY_TOKEN." }));
    body.push(stepNote("ci"));
    var chip = step.done ? ["ok", "Done"] : ["", "Not set up"];
    return setupStep(3, "ci", step, chip, step.done ? step.detail : null,
                     step.done ? [] : body, isCurrent);
  }

  // The agent the host saw last, by the name `start --connect` gave it.
  function agentDoneLine(state) {
    var a = (state.agents || []).filter(function (x) {
      return x.scope === "repros" && !x.revoked;
    })[0];
    return agentLabel(a && a.name) +
      " is connected with read-only access. It can't record a verdict on its own fix.";
  }
  function agentStep(state, step) {
    var command = "npx stepstitch start --connect claude";
    var body = step.done ? [] : [
      el("p", { class: "sp-text", text: "Give your agent read-only access to the evidence. " +
        "Start StepStitch with it connected:" }),
      el("div", { class: "cmd" }, [
        el("code", {}, [el("span", { class: "prompt", "aria-hidden": "true", text: "$ " }),
                        document.createTextNode(command)]),
        copyBtn(function () { return command; }, "Copy")
      ]),
      el("p", { class: "sp-hint" }, [
        document.createTextNode("Codex and Gemini work too. Or issue a token yourself in "),
        el("button", { class: "link", text: "Agents", onclick: function () { go("agents"); } }),
        document.createTextNode(".")
      ])
    ];
    var chip = step.done ? ["ok", "Done"] : ["", "Not set up"];
    return setupStep(4, "agent", step, chip, step.done ? agentDoneLine(state) : null, body,
                     false);
  }

  // Behind the Technical switch: the readiness items as the host reports them, raw codes
  // and all.
  function setupTechnical(state) {
    var items = ((state.status || {}).readiness || []).concat(
      (state.execution || {}).blockers || []);
    return box("Readiness, as the host reports it", [
      items.length
        ? el("ul", { class: "tight mono" }, items.map(function (i) {
            return el("li", { text: i.id + (i.ready === false ? " (not ready)" : "") + ": " +
                                    (i.title || "") + ". " + (i.detail || "") });
          }))
        : el("p", { class: "muted", text: "No readiness items." }),
      el("p", { class: "note", text: "GET /admin/setup, /admin/config/repro and the newest " +
        "capture's /execution." })
    ]);
  }
  // ---- end of the setup section -------------------------------------------------------------

  // ---- overview ----------------------------------------------------------------------------
  // The landing screen. Every number comes from the `overview` block on /shapes, computed
  // server-side by service/stepstitch_service/metrics.py — which is where it is unit-tested.
  //
  // It used to be recomputed here in JavaScript, mirroring that module. Mirrored maths is not
  // tested maths: the module had full coverage and was imported by nothing, so the arithmetic
  // actually on screen was the one copy nobody checked. A dashboard that quietly computes the
  // wrong number is worse than no dashboard, which only holds if the tested code is the code
  // that runs. This function now just reshapes the payload for rendering.

  function overviewMetrics(ov) {
    ov = ov || {};
    var stages = {};
    (ov.stages || []).forEach(function (r) { stages[r.stage] = r.count; });
    return {
      open: ov.open || 0,
      people: ov.people_affected || 0,
      fixed: ov.fixed || 0,
      repeat: ov.repeat_rate || 0,
      days: ov.days || [],
      series: ov.series || [],
      stages: STAGES.map(function (st) { return { st: st, n: stages[st.id] || 0 }; })
                    .filter(function (r) { return r.n; }),
      pages: ov.pages || [],
      total: ov.total || 0
    };
  }

  // Catmull-Rom -> cubic bezier. A polyline reads as a chart; a smoothed one reads as a
  // designed chart, and the shape of the data is unchanged.
  function smoothPath(series, w, h, close) {
    var hi = Math.max.apply(null, series) || 1, pad = 6;
    var p = series.map(function (v, i) {
      return [i * (w / Math.max(1, series.length - 1)),
              pad + (h - pad) * (1 - v / hi)];
    });
    // Catmull-Rom tangents are derived from a point's NEIGHBOURS, so a spiky series
    // (0 -> peak -> 0, the normal shape here) throws control points well outside the
    // plot band — measured -21 and +197 in a 170-tall box, which spilled the area fill
    // under the baseline and clipped the stroke at the top. A cubic bezier is contained
    // in the convex hull of its control points, so clamping their y into [pad, h] is a
    // guarantee of containment, not a nudge. x needs no clamp: it is monotonic by
    // construction and the ends repeat their endpoint.
    function clampY(y) { return y < pad ? pad : (y > h ? h : y); }
    var d = "M" + p[0][0].toFixed(1) + "," + p[0][1].toFixed(1);
    for (var i = 0; i < p.length - 1; i++) {
      var p0 = i ? p[i - 1] : p[0], p1 = p[i], p2 = p[i + 1];
      var p3 = (i + 2 < p.length) ? p[i + 2] : p2;
      d += " C" + (p1[0] + (p2[0] - p0[0]) / 6).toFixed(1) + "," +
                  clampY(p1[1] + (p2[1] - p0[1]) / 6).toFixed(1) + " " +
                  (p2[0] - (p3[0] - p1[0]) / 6).toFixed(1) + "," +
                  clampY(p2[1] - (p3[1] - p1[1]) / 6).toFixed(1) + " " +
                  p2[0].toFixed(1) + "," + p2[1].toFixed(1);
    }
    if (close) d += " L" + p[p.length - 1][0].toFixed(1) + "," + h + " L" +
                    p[0][0].toFixed(1) + "," + h + " Z";
    return d;
  }

  function areaChart(series, w, h) {
    var root = svg("svg", { viewBox: "0 0 " + w + " " + h, preserveAspectRatio: "none",
                            width: "100%", height: String(h), class: "chart" });
    var defs = svg("defs", {}, []);
    var g = svg("linearGradient", { id: "ovg", x1: "0", y1: "0", x2: "0", y2: "1" }, [
      svg("stop", { offset: "0", "stop-color": "var(--accent)", "stop-opacity": ".38" }),
      svg("stop", { offset: "1", "stop-color": "var(--accent)", "stop-opacity": "0" })
    ]);
    var l = svg("linearGradient", { id: "ovl", x1: "0", y1: "0", x2: "1", y2: "0" }, [
      svg("stop", { offset: "0", "stop-color": "var(--accent-2)" }),
      svg("stop", { offset: "1", "stop-color": "var(--accent)" })
    ]);
    defs.appendChild(g); defs.appendChild(l); root.appendChild(defs);
    for (var i = 0; i <= 4; i++) {
      root.appendChild(svg("line", { x1: 0, y1: (h * i / 4).toFixed(0), x2: w,
        y2: (h * i / 4).toFixed(0), stroke: "var(--tint-2)" }));
    }
    root.appendChild(svg("path", { d: smoothPath(series, w, h, true), fill: "url(#ovg)" }));
    root.appendChild(svg("path", { d: smoothPath(series, w, h), fill: "none",
      stroke: "url(#ovl)", "stroke-width": "2.2", "stroke-linecap": "round" }));
    return root;
  }

  function donut(rows, size) {
    var thick = 15, r = (size - thick) / 2, c = size / 2, circ = 2 * Math.PI * r;
    var total = rows.reduce(function (a, x) { return a + x.n; }, 0) || 1;
    var root = svg("svg", { width: String(size), height: String(size),
                            viewBox: "0 0 " + size + " " + size });
    root.appendChild(svg("circle", { cx: c, cy: c, r: r.toFixed(2), fill: "none",
      stroke: "var(--tint-2)", "stroke-width": thick }));
    var off = 0;
    rows.forEach(function (row) {
      var seg = circ * row.n / total;
      root.appendChild(svg("circle", { cx: c, cy: c, r: r.toFixed(2), fill: "none",
        stroke: "var(--s-" + row.st.id + ")", "stroke-width": thick,
        "stroke-dasharray": (seg - 2).toFixed(2) + " " + (circ - seg + 2).toFixed(2),
        "stroke-dashoffset": (-off).toFixed(2),
        transform: "rotate(-90 " + c + " " + c + ")" }));
      off += seg;
    });
    return root;
  }

  async function renderOverview() {
    var ticket = viewTicket("trends");
    mountLoading(skeleton("board"), ticket);
    var shapes, status, overview;
    try {
      var data = await api("/shapes");
      shapes = data.shapes || [];
      overview = data.overview || {};   // computed by metrics.py, not re-derived here
      noteOverview(overview);
      status = await adminApi("/status").catch(function () { return lastStatus || {}; });
      lastStatus = status;
      if (guideReady) await guideReady;
    } catch (e) { return mount(fail(e), ticket); }
    if (stale(ticket)) return;   // the person moved on while this loaded

    lastShapes = shapes;
    renderStageNav();
    if (!shapes.length) return mount(firstScreen(status), ticket);
    // With the guide open, its button is this page's one primary action.
    var guided = guideOn() && guideMode() === "open";

    var m = overviewMetrics(overview);
    var days = m.days;
    var root = el("div", { class: "ov" });

    // Hero: the one number that matters, and the constellation of what is behind it.
    var top = shapes.slice().sort(function (a, b) {
      return (b.occurrences || 0) - (a.occurrences || 0); }).slice(0, 6);
    var POS = [[40, 24, 76], [3, 4, 42], [7, 60, 50], [72, 2, 44], [78, 56, 38], [28, 80, 36]];
    var cst = el("div", { class: "cst" }, top.map(function (s, i) {
      var p = POS[i] || POS[0];
      // These buttons contain only an SVG glyph, so `title` is their sole visible label —
      // and title alone is not a reliable accessible name. Name them explicitly.
      var label = s.plain_summary || "Open this failure";
      var node = el("button", { class: "cnode" + (i ? "" : " lead"),
        style: "left:" + p[0] + "%;top:" + p[1] + "%",
        title: label, "aria-label": label,
        onclick: function () { openShape(s.shape_id); } },
        [glyph(s.fingerprint, p[2])]);
      if (!i) node.appendChild(el("span", { class: "cl",
        text: (s.plain_summary || "").split(":")[0].trim() }));
      return node;
    }));

    root.appendChild(el("div", { class: "hero" }, [
      el("div", {}, [
        el("p", { class: "eyebrow", text: "Last 30 days" }),
        el("h1", {}, [
          el("b", { text: m.open + (m.open === 1 ? " failure" : " failures") }),
          el("br"), document.createTextNode(m.open === 1 ? "is open right now."
                                                         : "are open right now.")
        ]),
        el("div", { class: "guide-slot" }),
        el("p", { class: "lede", text: "They affected " + m.people.toLocaleString() +
          (m.people === 1 ? " person. " : " people. ") + m.fixed +
          (m.fixed === 1 ? " was" : " were") +
          " proven fixed, each verified by a test that failed before the fix and passed " +
          "after it. Nothing here was learned from anyone's screen." }),
        el("div", { class: "cta" }, [
          el("button", { class: guided ? "ghost" : "primary", text: "Work the queue",
                         onclick: function () { go("board"); } }),
          el("button", { class: "ghost", text: "See what agents can read",
                         onclick: function () { go("agents"); } })
        ])
      ]),
      cst
    ]));

    // Metric stripe.
    var tiles = [
      ["Open failures", String(m.open), m.total + " tracked in total"],
      ["People affected", m.people.toLocaleString(), "across open failures"],
      ["Proven fixed", String(m.fixed), "red then green, verified"],
      ["Repeat rate", m.repeat + "%", "failures you had fixed before"]
    ];
    root.appendChild(el("div", { class: "stripe" }, tiles.map(function (t) {
      return el("div", { class: "st" }, [
        el("div", { class: "k", text: t[0] }),
        el("div", { class: "v", text: t[1] }),
        el("div", { class: "d", text: t[2] })
      ]);
    })));

    // Trend + stage mix. The series is PEOPLE per day, not new-failures per day: a real
    // deployment produces a handful of distinct failures a month, so plotting those drew a
    // flat line with a couple of spikes and read as "nothing is happening" while eighty-odd
    // people were hitting them. Same data, honest resolution.
    var total = m.series.reduce(function (a, b) { return a + b; }, 0);
    var avg = days.length ? (total / days.length).toFixed(1) : "0.0";
    root.appendChild(el("div", { class: "two" }, [
      el("div", { class: "card accent" }, [
        el("div", { class: "ch" }, [
          el("h2", { text: "People affected" }),
          el("span", { class: "sub", text: "per day, last 30 days" }),
          el("span", { class: "rt", text: avg + " a day on average" })
        ]),
        areaChart(m.series, 660, 170),
        el("div", { class: "axis" }, [
          el("span", { text: days[0] || "" }), el("span", { text: days[14] || "" }),
          el("span", { text: "today" })
        ])
      ]),
      el("div", { class: "card" }, [
        el("div", { class: "ch" }, [
          el("h2", { text: "Where they stand" }),
          el("span", { class: "sub", text: m.open + " open" })
        ]),
        el("div", { class: "ringwrap" }, [
          donut(m.stages, 132),
          el("div", { class: "ringmid" }, [
            el("div", { class: "b", text: String(m.open) }),
            el("div", { class: "s", text: "open" })
          ]),
          el("div", { class: "legend" }, m.stages.map(function (row) {
            return el("div", { class: "lg" }, [
              el("span", { class: "sw", style: "background:var(--s-" + row.st.id + ")" }),
              el("span", { text: tech ? row.st.label : row.st.plain }),
              el("span", { class: "n", text: String(row.n) })
            ]);
          }))
        ])
      ])
    ]));

    // Worst-hit pages + latest.
    var hi = m.pages.length ? m.pages[0].people : 1;
    root.appendChild(el("div", { class: "two" }, [
      el("div", { class: "card" }, [
        el("div", { class: "ch" }, [
          el("h2", { text: "Worst-hit pages" }),
          el("span", { class: "sub", text: "by people affected" })
        ]),
        el("div", {}, m.pages.map(function (p) {
          return el("div", { class: "prow" }, [
            el("span", { class: "nm", text: tech ? p.route : pageName(p.route) }),
            el("span", { class: "bar" }, [
              el("span", { class: "fill",
                           style: "width:" + Math.round(p.people / hi * 100) + "%" })
            ]),
            el("span", { class: "n", text: p.people + (p.people === 1 ? " person" : " people") })
          ]);
        }))
      ]),
      el("div", { class: "card" }, [
        el("div", { class: "ch" }, [
          el("h2", { text: "Latest" }),
          el("span", { class: "sub", text: "newest first" }),
          el("span", { class: "rt", text: "View all", onclick: function () { go("board"); },
                       style: "cursor:pointer" })
        ]),
        el("div", {}, shapes.slice(0, 5).map(function (s) {
          return el("button", { class: "orow",
                                onclick: function () { openShape(s.shape_id); } }, [
            glyph(s.fingerprint, 22),
            el("span", { class: "t", text: headlineFor(s) }),
            el("span", { class: "pp", text: (s.occurrences || 0) +
              ((s.occurrences || 0) === 1 ? " person" : " people") }),
            el("span", { class: "wh", text: relativeDay(s.last_seen) || "" })
          ]);
        }))
      ])
    ]));

    mount(root, ticket);
  }

  // "/accounts/:id/transfer" -> "Transfer". Mirrors humanize.page_name.
  function pageName(route) {
    var segs = String(route || "").split("/").filter(Boolean);
    for (var i = segs.length - 1; i >= 0; i--) {
      if (!/^[:{*]/.test(segs[i]) && !/^\d+$/.test(segs[i])) {
        var w = segs[i].replace(/[-_.]+/g, " ");
        return w.charAt(0).toUpperCase() + w.slice(1);
      }
    }
    return "Home";
  }

  // ---- board ----------------------------------------------------------------------------
  // An empty column is information too: "nothing invalid" is a different sentence from
  // "nothing fixed yet", so each says its own.
  // `label` is the technical name; `plain` is what a support lead or QA engineer reads. The
  // stage IDs are the contract — only the wording changes with the toggle.
  var STAGES = [
    { id: "untriaged", label: "Untriaged", plain: "Waiting for a test run",
      why: "no verdict recorded yet",
      // Careful wording: freezing a session RUNS the reproduction and measures a red run,
      // so "nobody has run the test" became false the moment local reproduction shipped.
      // What is actually missing at this stage is a recorded verdict on a FIX.
      teach: "No fix has been verified for these yet. StepStitch may already have " +
             "reproduced them locally. A verdict is recorded once a fix is checked.",
      blank: "Nothing waiting. Everything here has been tested." },
    { id: "known_shape", label: "Known failure", plain: "Seen before",
      why: "you have fixed this before",
      teach: "These broke the same way as something you already fixed. Start from that fix " +
             "rather than from scratch.",
      blank: "No repeats. Everything here is new to you." },
    { id: "repro_invalid", label: "Repro invalid", plain: "Test needs fixing",
      why: "the test passed before the fix",
      teach: "The test we generated passed even before the fix, so it is not catching this " +
             "bug and needs adjusting.",
      blank: "Every test caught the bug it was written for." },
    { id: "reproduced", label: "Reproduced", plain: VOCAB.reproduced,
      why: "reproduced, awaiting a fix",
      teach: "The test fails exactly as reported, so the bug is real and reproducible. It is " +
             "waiting on a fix.",
      blank: "Nothing that fails as reported is waiting on a fix." },
    { id: "fix_failed", label: "Fix failed", plain: "Still broken",
      why: "still failing after a fix",
      teach: "Someone shipped a fix, but the test still fails. The bug is not gone.",
      blank: "No fix has regressed." },
    { id: "fixed", label: "Fixed", plain: VOCAB.confirmed_fixed,
      why: "failed before the fix, passed after",
      teach: "The test failed before the fix and passed after it. That is the only thing we " +
             "accept as proof, and it is what fills the memory this console matches against.",
      blank: "Nothing proven fixed yet. Connect CI so results get reported." }
  ];
  var ALWAYS_SHOWN = { untriaged: 1, known_shape: 1, reproduced: 1, fixed: 1 };

  // One failure = one row. A list scales to hundreds where columns stop working around thirty,
  // and it is what a keyboard-driven tool actually wants.
  function shapeRow(shape, index) {
    var fp = shape.fingerprint || {};
    var meta = [];
    if (tech) {
      if (fp.failing_status) meta.push(String(fp.failing_status));
      else if (fp.exception_type) meta.push(fp.exception_type);
    }
    var row = el("button", { class: "row", "data-idx": String(index),
                             onclick: function () { openShape(shape.shape_id); } }, [
      glyph(fp, 20),
      el("span", { class: "rt" + (tech ? " mono" : ""), text: headlineFor(shape) }),
      shape.prior_fixes && shape.prior_fixes.length
        ? el("span", { class: "seen", text: tech
            ? Math.round((shape.prior_fixes[0].similarity || 0) * 100) + "% match"
            : "fixed before" })
        : null,
      el("span", { class: "meta" }, meta.map(function (m) {
        return el("span", { text: m });
      }).concat([
        el("span", { class: "cnt", text: shape.occurrences === 1
          ? "1 person" : shape.occurrences + " people" }),
        el("span", { class: "when", text: relativeDay(shape.last_seen) || "" })
      ]))
    ]);
    return row;
  }

  // Free-text filter across everything a person might search by, in either register.
  function matchesQuery(shape) {
    if (!query) return true;
    var fp = shape.fingerprint || {};
    return [shape.plain_summary, shape.stage_label, fp.route, fp.diagnostic_type,
            fp.exception_type, fp.failing_status, fp.terminal_selector]
      .filter(Boolean).join(" ").toLowerCase().indexOf(query) >= 0;
  }

  var rowShapes = [];       // flat, in render order — what j/k and Enter walk
  var selectedRow = -1;

  async function renderBoard() {
    var ticket = viewTicket("board");
    mountLoading(skeleton("board"), ticket);
    var data, status;
    try {
      data = await api("/shapes");
      status = await adminApi("/status").catch(function () { return lastStatus || {}; });
      lastStatus = status;
    } catch (e) { return mount(fail(e), ticket); }
    if (stale(ticket)) return;   // the person moved on while this loaded
    noteOverview(data.overview);

    var shapes = data.shapes || [];
    lastShapes = shapes;
    renderStageNav();

    // Nothing to show yet is not an error — it means setup is unfinished. Say what to do next.
    if (!shapes.length) return mount(firstScreen(status), ticket);

    var visible = shapes.filter(matchesQuery).filter(function (s) {
      return !stageFilter || s.stage === stageFilter;
    });
    // No title on the board: the guide docks first, so its button leads the page.
    var wrap = el("div", {}, [el("div", { class: "guide-slot" })]);
    rowShapes = [];

    if (query || stageFilter) {
      wrap.appendChild(el("div", { class: "setupbar" }, [
        el("span", { text: "Showing " + visible.length + " of " + shapes.length +
                           (shapes.length === 1 ? " failure" : " failures") }),
        el("button", { class: "link", text: "Clear", onclick: function () {
          query = ""; stageFilter = null; searchEl.value = ""; renderNav(); renderBoard();
        } })
      ]));
    }

    if (!visible.length) {
      wrap.appendChild(el("p", { class: "listempty",
        text: "Nothing matches. Try a different search, or clear the filter." }));
      return mount(wrap, ticket);
    }

    // Grouped by stage with sticky headers — the pipeline is still legible, but vertically,
    // so it survives hundreds of rows.
    STAGES.forEach(function (stage) {
      var items = visible.filter(function (s) { return s.stage === stage.id; });
      if (!items.length) return;
      var collapsed = pref("fold_" + stage.id, false);
      var body = el("div", {});
      var head = el("div", { class: "ghead" + (collapsed ? " collapsed" : ""),
                             role: "button", tabindex: "0" }, [
        el("span", { class: "chev", text: "▼" }),
        el("span", { class: "gname", text: tech ? stage.label : stage.plain }),
        el("span", { class: "gct", text: String(items.length) }),
        el("span", { class: "gwhy", text: stage.why })
      ]);
      function toggleFold() {
        collapsed = !collapsed;
        setPref("fold_" + stage.id, collapsed);
        head.className = "ghead" + (collapsed ? " collapsed" : "");
        body.hidden = collapsed;
      }
      head.onclick = toggleFold;
      head.onkeydown = function (e) {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleFold(); }
      };
      wrap.appendChild(head);

      // A group explains itself the first time it actually has something in it — the moment
      // the concept becomes relevant, rather than in a tour up front.
      var note = teach("col_" + stage.id, stage.teach);
      if (note) body.appendChild(note);

      items.forEach(function (s) {
        body.appendChild(shapeRow(s, rowShapes.length));
        rowShapes.push(s);
      });
      body.hidden = collapsed;
      wrap.appendChild(body);
    });
    mount(wrap, ticket);
  }

  // ---- guide, next action and lifecycle (0.15.0) ------------------------------------------
  // One primary action per page. nextAction() picks it from what the host recorded, and the
  // failure page and the guide both render that same object, so they cannot disagree. The
  // guide's steps come from GET /admin/guide (derived server-side, never from clicks); only
  // step 4 is remembered here, in this browser, once the proof has been downloaded.
  var MIN_RED_RUNS = 5;
  var DEMO_APP_ID = "demo-bank";
  var RECORDED_LABEL = "Recorded example. Run it yourself with npx stepstitch start --demo";
  var STEP_IDS = ["bug", "run", "fix", "proof"];
  var GUIDE_STEPS = {
    bug: { title: "A customer hit this bug", todo: "Open what they reported.",
           done: "You opened what they reported.",
           card: "A customer's transfer failed. Open the failure to see what StepStitch " +
                 "recorded, and what it never records." },
    run: { title: "Run the test StepStitch wrote", todo: "In a real browser, 5 times.",
           done: "Failed 5 of 5, as it should.",
           card: "It runs in a real browser, 5 times, plus a hidden check your agent never " +
                 "sees." },
    fix: { title: "Apply the fix and verify it", todo: "A real commit in the demo app.",
           done: "Passed 5 of 5. Hidden check passed.",
           card: "Apply a one-line fix as a real commit in the demo app, then run the same " +
                 "test against that commit." },
    proof: { title: "Check the signed proof", todo: "Offline, with one command.",
             done: "Downloaded and ready to check offline.",
             card: "Download the proof, then check it yourself. No StepStitch server needed." }
  };
  // Rough minutes each step takes, for the "About n minutes left" line.
  var STEP_MINUTES = { bug: 0.5, run: 3, fix: 3, proof: 0.5 };
  var BUSY_TEXT = {
    freeze: "Running it 5 times, plus the hidden check…",
    install: "Installing the test browser…",
    fix: "Applying the fix…",
    verify: "Running it 5 times, plus the hidden check…",
    proof: "Preparing the proof…",
    reset: "Starting over…",
    "setup-test": "Saving, then running it 5 times…",
    "setup-save": "Saving…"
  };

  var guide = null;        // GET /admin/guide, or the recorded example on the hosted console
  var guideReady = null;   // the first load, so a deep-linked page waits for it
  var runner = null;       // GET /admin/demo/runner, read only while step 2 is current
  var runnerChecking = false;   // that read takes seconds, so it never blocks a page
  var runnerRepolls = 0;        // the host may still be looking for the browser (checking)
  var busy = null;         // the action in flight; one at a time
  var outcome = {};        // action id -> { tone, text }, from its last run in this tab
  var lastAct = null;      // the action that ran most recently
  var pageShape = null;    // the failure page on screen, so the guide can use its action
  var pageTrace = null;
  var pageNext = null;
  var selectTab = null;    // switches the failure page's tab; set by shapeDetail
  var demoFix = loadDemoFix();

  function loadDemoFix() {
    try { return JSON.parse(sessionStorage.getItem("ss_demo_fix") || "null"); }
    catch (e) { return null; }
  }
  function saveDemoFix() {
    try {
      if (demoFix) sessionStorage.setItem("ss_demo_fix", JSON.stringify(demoFix));
      else sessionStorage.removeItem("ss_demo_fix");
    } catch (e) { /* private mode */ }
  }

  // Like req(), but a refusal carries the host's own reason, never just "HTTP 409".
  async function callHost(base, path, opts) {
    var o = opts || {};
    var res = await fetch(base + path, { method: o.method || "GET",
      headers: Object.assign({}, hdr(), o.headers || {}), body: o.body });
    var data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      var d = data && data.detail;
      var err = new Error(typeof d === "string" && d ? d : "The host answered " + res.status + ".");
      err.status = res.status;
      throw err;
    }
    return data || {};
  }
  function saveBlob(blob, name) {
    var url = URL.createObjectURL(blob);
    var a = el("a", { href: url });
    a.download = name;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 0);
  }
  async function fetchDownload(path, fallbackName, forceName) {
    var res = await fetch(API + path, { headers: hdr() });
    if (!res.ok) {
      var d = null;
      try { d = (await res.json()).detail; } catch (e) { d = null; }
      throw new Error(typeof d === "string" && d ? d : "The host answered " + res.status + ".");
    }
    saveBlob(await res.blob(), forceName ||
                               filenameFrom(res.headers.get("Content-Disposition")) || fallbackName);
  }
  function capital(s) { s = String(s || ""); return s.charAt(0).toUpperCase() + s.slice(1); }
  function shortSha(s) { return String(s || "").slice(0, 7); }

  // ---- what the referee recorded --------------------------------------------------------
  // NULL referee columns arrive as a null `referee`: "not run yet", never done.
  function refereeOf(trace) {
    var r = ((trace || {}).execution || {}).referee;
    return r && typeof r.red_runs === "number" && typeof r.red_failures === "number" ? r : null;
  }
  function unanimousRed(r) {
    // red_verdict: a row frozen before a dead app stopped counting as red can say 5 of 5
    // for a page that never opened. Only a frozen "reproduced" is a red baseline.
    return !!r && r.red_verdict === "reproduced" &&
           r.red_runs === r.red_failures && r.red_runs >= MIN_RED_RUNS;
  }
  function verifiedFix(trace) {
    var f = ((trace || {}).execution || {}).latest_fix;
    return f && f.verdict === "confirmed_fixed" ? f : null;
  }
  function lifecycleStage(trace, frozen, verification) {
    var state = ((trace || {}).execution || {}).execution_state;
    if (verification || state === "confirmed_fixed") return "fixed";
    if (unanimousRed(frozen)) return "failing";
    return "written";
  }
  function runnerReady(r) { return !!(r && r.node && r.packages && r.browser); }

  function freezeWords(res) {
    if (res.status === "refused") {
      return { tone: "bad", text: "It could not run. " + capital(res.detail || "") };
    }
    var c = res.confidence;
    if (!c) return { tone: "warn", text: capital(res.detail || "Nothing was run.") };
    if (c.unanimous && c.failed >= MIN_RED_RUNS) {
      return { tone: "ok", text: "Failed " + c.failed + " of " + c.runs + " runs, as it should." +
        (res.held_out === "armed" ? " Hidden check armed."
                                  : " The hidden check did not catch it, so it is off.") };
    }
    return { tone: "warn", text: "Failed " + c.failed + " of " + c.runs + " runs. " +
                                 capital(res.detail || "") };
  }
  var FIX_WORDS = {
    still_failing: "Still failing the same way. Not a fix.",
    different_failure: "It still fails, in a different way. Not a fix.",
    held_out_failed: VOCAB.held_out_failed + ". Not a fix.",
    unable_to_verify: "No reliable answer. Not a fix."
  };
  function verifyWords(res) {
    if (res.status === "refused") {
      return { tone: "bad", text: "It could not run. " + capital(res.detail || "") };
    }
    var c = res.confidence || {};
    var counts = typeof c.passed === "number" ? "Passed " + c.passed + " of " + c.runs + "." : "";
    if (res.verdict === "fixed") {
      return { tone: "ok", text: counts + (res.held_out === "passed" ? " Hidden check passed."
        : (res.held_out === "failed" ? " Failed the hidden check." : " No hidden check ran.")) };
    }
    return { tone: "bad", text: (FIX_WORDS[res.verdict] || "No verdict. Not a fix.") +
                                (res.detail ? " " + capital(res.detail) : "") };
  }

  // ---- the actions (shared by the page and the guide) ------------------------------------
  async function perform(id, work) {
    if (busy) return;
    busy = id;
    lastAct = id;
    delete outcome[id];
    paintBusy();
    try { outcome[id] = await work(); }
    catch (e) { outcome[id] = { tone: "bad", text: e && e.message ? e.message : String(e) }; }
    busy = null;
    await refreshAfterAction();
  }
  function paintBusy() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-act]"), function (b) {
      b.disabled = !!busy;
      if (busy && b.getAttribute("data-act") === busy) b.textContent = BUSY_TEXT[busy] || "Working…";
    });
  }
  async function refreshAfterAction() {
    await loadGuide();
    renderNav();
    if (currentShapeId) await openShape(currentShapeId, { fromHash: true, refresh: true });
    else await go(current, { fromHash: true });
    var next = document.querySelector("#guide [data-act]") || document.querySelector("[data-act]");
    if (next && (document.activeElement === document.body || !document.activeElement)) {
      next.focus();
    }
  }
  function actFreeze(traceId) {
    return perform("freeze", async function () {
      return freezeWords(await callHost(ADMIN, "/session/" + traceId + "/freeze",
        jsonPost({ runs: MIN_RED_RUNS, timeout_seconds: 120 })));
    });
  }
  function actInstall() {
    return perform("install", async function () {
      var res = await callHost(ADMIN, "/demo/runner/install", { method: "POST" });
      runner = null;    // re-checked by loadGuide
      if (res.error) return { tone: "bad", text: res.error };
      return { tone: "ok", text: "The test browser is installed." };
    });
  }
  function actApplyFix(traceId) {
    return perform("fix", async function () {
      var res = await callHost(ADMIN, "/demo/apply-fix", { method: "POST" });
      demoFix = { trace: traceId, sha: res.fixed_commit, base: res.base_commit || null,
                  diff: res.diff || "", repo: res.repo || "" };
      saveDemoFix();
      return { tone: "ok", text: "Committed " + shortSha(res.fixed_commit) +
                                 " in the demo app. Now verify it." };
    });
  }
  function actVerify(traceId, fix) {
    return perform("verify", async function () {
      return verifyWords(await callHost(ADMIN, "/session/" + traceId + "/verify-fix",
        jsonPost({ runs: MIN_RED_RUNS, timeout_seconds: 120, fixed_commit: fix.sha,
                   base_commit: fix.base || undefined })));
    });
  }
  function actProof(traceId) {
    return perform("proof", async function () {
      // Saved as fixproof.json, the exact name the offline check command uses.
      await fetchDownload("/session/" + traceId + "/fixproof/download", "fixproof.json",
                          "fixproof.json");
      setPref("guide_proof_" + traceId, true);
      return { tone: "ok", text: "Saved fixproof.json." };
    });
  }
  function actReset() {
    if (!window.confirm("Start the demo over? The bug goes back into the demo app, and its " +
                        "test runs and fix are cleared.")) return;
    return perform("reset", async function () {
      await callHost(ADMIN, "/demo/reset", { method: "POST" });
      if (guide && guide.trace_id) setPref("guide_proof_" + guide.trace_id, false);
      demoFix = null;
      saveDemoFix();
      outcome = {};
      runner = null;
      return { tone: "ok", text: "The demo is back at the start." };
    });
  }
  // Quick actions: no re-render, just say it worked on the button itself.
  function quick(button, work, doneText) {
    var original = button.textContent;
    button.disabled = true;
    work().then(function () { button.textContent = doneText; })
          .catch(function (e) { button.textContent = e && e.message ? e.message : "Unavailable"; })
          .then(function () {
            setTimeout(function () { button.textContent = original; button.disabled = false; },
                       1800);
          });
  }
  function copyPacket(traceId) {
    // Rejects with a plain sentence when nothing was copied, so the button never says
    // "Copied" for a packet that is not on the clipboard.
    return api("/session/" + traceId + "/agent-packet").then(function (packet) {
      return copyText(JSON.stringify(packet, null, 2));
    });
  }
  function specDownload(traceId) {
    return fetchDownload("/session/" + traceId + "/playwright/download", "repro.spec.ts");
  }

  // ---- the one next action --------------------------------------------------------------
  // -> { id, label, title, why, run }. A null label means nothing can be pressed (no Node).
  // `opts.fromList`: asked from the Needs-you list, which shows the general action. The demo's
  // own steps (apply the fix, verify it) belong to the guide and the failure page.
  // Mirrors metrics.PROOF_FAILED_VERDICTS: a fix was tried and its proof did not hold.
  var PROOF_FAILED = { held_out_failed: 1, tests_modified: 1, not_fixed: 1 };
  var PROOF_WHY = {
    held_out_failed: "A fix passed the visible test but not the hidden check.",
    tests_modified: "A fix was reported, but it changed the tests that judge it.",
    not_fixed: "A fix was tried, and the test still fails."
  };
  function proofFailedVerdict(ex) {
    var hit = ((ex || {}).verifications || []).filter(function (v) {
      return PROOF_FAILED[v.verdict];
    })[0];
    return hit ? hit.verdict : null;
  }
  function reviewFixAction(tried) {
    return { id: "review-fix", label: "Review the fix", title: "Next: review the fix",
      why: PROOF_WHY[tried] + " It does not count as fixed. The test runs show what happened.",
      run: function () { if (selectTab) selectTab("verify"); } };
  }
  function nextAction(trace, frozen, verification, opts) {
    if (trace && trace.execution === null) {
      // The failure's state could not be read. Guessing from nothing would offer "Run the
      // test 5 times" on a test that already has its red result, and a second run would
      // replace it. So nothing is offered but reading it again.
      return { id: "retry", label: "Retry", title: "Couldn't read this failure's state",
        why: "Nothing is offered until it is read, so no step runs twice by mistake.",
        run: function () {
          if (currentShapeId) openShape(currentShapeId, { fromHash: true, refresh: true });
        } };
    }
    var ex = (trace || {}).execution || {};
    var id = (trace || {}).id;
    var local = !!(lastStatus && lastStatus.local_mode);
    var fixed = !!verification || ex.execution_state === "confirmed_fixed";
    var demoTrace = !(opts && opts.fromList) && guideOn() && !guide.recorded &&
                    guide.trace_id === id;
    if (DEMO) {
      // The hosted console is read-only: its actions open what was recorded.
      if (fixed) {
        return { id: "see-proof", label: "See the proof it's fixed",
          title: "This failure is fixed, and the fix is proven",
          why: "Recorded example. The test failed before the fix and passed after it.",
          run: function () { if (selectTab) selectTab("verify"); } };
      }
      if (proofFailedVerdict(ex)) return reviewFixAction(proofFailedVerdict(ex));
      return { id: "spec", label: "Download .spec.ts", title: "Next: run this test",
        why: "Recorded example. The test is plain Playwright, so it runs anywhere.",
        run: function (b) { quick(b, function () { return specDownload(id); }, "Downloaded"); } };
    }
    if (fixed) {
      if (demoTrace && pref("guide_proof_" + id, false)) {
        return { id: "setup", label: "Set up my app", title: "Next: connect your own app",
          why: "You've seen the whole loop on the demo app. Connect your own app to catch " +
               "real bugs the same way.",
          run: function () { go("setup"); } };
      }
      return { id: "proof", label: "Download the proof", title: "Next: download the proof",
        why: "The test failed before the fix and passed after it. The proof is a signed " +
             "file anyone can check offline.",
        run: function () { return actProof(id); } };
    }
    var tried = proofFailedVerdict(ex);
    if (tried) return reviewFixAction(tried);
    var blockers = ex.blockers || [];
    if (ex.execution_state === "draft" && blockers.length) {
      // The plain sentence from the host's table, and (where the console can make it) the
      // fix on the spot. The raw item stays under Technical, in the execution stripe.
      var b0 = explainBlocker(blockers[0]);
      return { id: "needs-setting", label: b0.field ? null : "Open Setup",
        title: "Next: this test needs one setting", why: b0.sentence, blocker: b0,
        run: function () { go("setup"); } };
    }
    if (!unanimousRed(frozen)) {
      if (!local) {
        return { id: "spec", label: "Download .spec.ts", title: "Next: run this test in your CI",
          why: "This host does not run tests itself. Run the test before and after the fix " +
               "in your CI, and report both results.",
          run: function (b) { quick(b, function () { return specDownload(id); }, "Downloaded"); } };
      }
      if (demoTrace && (runnerChecking || (runner && runner.checking))) {
        return { id: "checking", label: null, tone: "",
          title: "Next: run the test 5 times on this machine",
          why: "Checking for the test browser on this machine. This takes a few seconds.",
          run: null };
      }
      if (demoTrace && runner && !runner.node) {
        return { id: "no-node", label: null, title: "Next: install Node to run the test",
          why: runner.detail, run: null };
      }
      if (demoTrace && runner && !runnerReady(runner)) {
        return { id: "install", label: "Install the test browser (about 150 MB, once)",
          title: "Next: install the test browser",
          why: "The test runs in a real browser on this machine. This is a one-time download, " +
               "and nothing about the app is sent anywhere.",
          run: function () { return actInstall(); } };
      }
      return { id: "freeze", label: "Run the test 5 times",
        title: "Next: run the test 5 times on this machine",
        why: "It should fail every time, because the bug is still in the app. Five failures " +
             "out of five means anyone, including your agent, can trust this test.",
        run: function () { return actFreeze(id); } };
    }
    if (demoTrace) {
      // The base commit is required by the demo's proof policy; a fix remembered without it
      // (an older tab) is applied again, which is a no-op that returns both commits.
      var fix = demoFix && demoFix.trace === id && demoFix.sha && demoFix.base ? demoFix : null;
      if (fix) {
        return { id: "verify", label: "Verify the fix", title: "Next: verify the fix",
          why: "Runs the same test 5 times against commit " + shortSha(fix.sha) +
               ", plus the hidden check.",
          run: function () { return actVerify(id, fix); } };
      }
      return { id: "fix", label: "Apply the fix", title: "Next: apply the fix",
        why: "Commits a one-line fix in the demo app's own git repo. Then the same test " +
             "checks it.",
        run: function () { return actApplyFix(id); } };
    }
    return { id: "agent", label: "Copy for agent", title: "Next: hand it to a developer or an agent",
      why: "The test fails " + frozen.red_failures + " of " + frozen.red_runs +
           (frozen.held_out_check === "armed" ? " and the hidden check is armed" : "") +
           ". A fix counts only when this same test passes.",
      run: function (b) { quick(b, function () { return copyPacket(id); }, "Copied"); } };
  }
  function actionButton(act, cls) {
    var b = el("button", { class: cls, "data-act": act.id,
                           text: busy === act.id ? (BUSY_TEXT[act.id] || "Working…") : act.label,
                           disabled: !!busy });
    b.onclick = function () { if (act.run) act.run(b); };
    return b;
  }

  // ---- the lifecycle strip --------------------------------------------------------------
  var LIFECYCLE = [["reported", "Reported"], ["written", VOCAB.draft],
                   ["failing", VOCAB.reproduced], ["fixed", VOCAB.confirmed_fixed]];
  function lifecycleStrip(stage, notes) {
    var reached = { written: 1, failing: 2, fixed: 3 }[stage] || 0;
    var n = notes || {};
    return el("ol", { class: "lifecycle", "aria-label": "Where this failure is" },
      LIFECYCLE.map(function (pair, i) {
        var cls = i <= reached ? "done" : (i === reached + 1 ? "cur" : "");
        if (pair[0] === "failing" && reached >= 2) cls += " red";
        return el("li", { class: cls, "aria-current": i === reached + 1 ? "step" : null }, [
          el("b", { text: pair[1] }),
          el("span", { text: n[pair[0]] || "" })
        ]);
      }));
  }

  // The top of the failure page: status, strip, the one next action, and its evidence.
  function failureTop(shape, trace) {
    var frozen = refereeOf(trace);
    var verification = verifiedFix(trace);
    var stage = lifecycleStage(trace, frozen, verification);
    var ex = trace.execution || {};
    var local = !!(lastStatus && lastStatus.local_mode);
    var act = nextAction(trace, frozen, verification);
    pageShape = shape; pageTrace = trace; pageNext = act;

    var needsSetting = stage === "written" && ex.execution_state === "draft" &&
                       (ex.blockers || []).length;
    var notes = {
      reported: relativeDay(shape.first_seen || shape.last_seen) || "",
      written: needsSetting ? "needs one setting" : "a Playwright test",
      failing: frozen ? ("Failed " + frozen.red_failures + " of " + frozen.red_runs +
                         (unanimousRed(frozen) ? "" : ", not every run"))
                      // A verified fix implies a measured red (confirmed_fixed needs
                      // pre_passed=false), even when this host has no referee numbers.
                      : (stage === "fixed" ? "failed before the fix"
                         : (local ? "run it 5 times" : "not run yet")),
      fixed: verification && typeof verification.runs === "number"
        ? "Passed " + verification.runs_passed + " of " + verification.runs
        : (stage === "fixed" ? "verified" : "after the fix")
    };
    var wrap = el("div", {});
    wrap.appendChild(lifecycleStrip(stage, notes));

    // Before and after, when this host measured both.
    if (stage === "fixed" && verification && typeof verification.runs === "number") {
      var held = verification.held_out_result;
      wrap.appendChild(el("div", { class: "ba" }, [
        el("div", { class: "r" }, [
          el("small", { text: "Before the fix" }),
          el("b", { text: frozen ? "Failed " + frozen.red_failures + " of " + frozen.red_runs
                                 : "Not run yet" }),
          el("span", { text: "The bug, as reported" })]),
        el("div", { class: "g" }, [
          el("small", { text: verification.fixed_commit
            ? "After commit " + shortSha(verification.fixed_commit) : "After the fix" }),
          el("b", { text: "Passed " + verification.runs_passed + " of " + verification.runs }),
          el("span", { text: "Same test, byte for byte" })]),
        el("div", { class: held === "passed" ? "g" : (held === "failed" ? "r" : "") }, [
          el("small", { text: "Hidden check" }),
          el("b", { text: held === "passed" ? "Passed"
                        : (held === "failed" ? "Failed the hidden check" : "Not run") }),
          el("span", { text: "Never shown to any agent" })])
      ]));
    }

    // The one next action, with the test itself one click away.
    var buttons = [];
    if (act.label) buttons.push(actionButton(act, "primary"));
    if (act.id !== "spec") {
      buttons.push(downloadBtn("/session/" + trace.id + "/playwright/download",
                               "Download .spec.ts"));
    }
    if (act.id !== "agent") {
      var copyLabel = tech ? "Copy safe agent packet" : "Copy for agent";
      var cp = el("button", { class: "ghost", text: copyLabel });
      cp.onclick = function () { quick(cp, function () { return copyPacket(trace.id); }, "Copied"); };
      buttons.push(cp);
    }
    if (tech) {
      buttons.push(downloadBtn("/session/" + trace.id + "/attestation/download",
                               "Download attestation"));
    }
    // A blocker the console can fix on the spot gets its field here, and the field's Save
    // is this page's one primary action.
    var fix = act.blocker && act.blocker.field
      ? blockerField(act.blocker, { onSaved: function () {
          openShape(currentShapeId, { fromHash: true, refresh: true });
        } })
      : null;
    var card = el("section", { class: "next-card primary-actions", "aria-label": "Next step" }, [
      el("h2", { text: act.title }),
      el("p", { class: "why", text: act.why || "" }),
      fix,
      el("div", { class: "row-actions" }, buttons)
    ]);
    // The Setup page's own save-and-test result stays on the Setup page.
    var said = lastAct && lastAct.indexOf("setup-") !== 0 && outcome[lastAct];
    if (said) card.appendChild(el("p", { class: "out " + said.tone, role: "status", text: said.text }));
    wrap.appendChild(card);

    // The demo's fix, as the commit it really is.
    if (demoFix && demoFix.trace === trace.id && demoFix.diff) {
      wrap.appendChild(diffBlock(demoFix));
    }

    // Behind the Technical switch: the execution projection, and re-baselining. The guard
    // above hides "Run the test 5 times" once a unanimous red exists, so a click after the
    // fix cannot quietly overwrite the red evidence; this is the deliberate way to do it.
    if (tech) {
      wrap.appendChild(workflowStripe(trace.execution));
      if (unanimousRed(frozen) && local && !DEMO) {
        var again = el("button", { class: "ghost", "data-act": "freeze",
                                   text: "Run the baseline again", disabled: !!busy });
        again.onclick = function () {
          if (window.confirm("Run the baseline again? It replaces the stored red result. Do " +
                             "this only while the bug is still in the app.")) {
            actFreeze(trace.id);
          }
        };
        wrap.appendChild(el("div", { class: "rebaseline" }, [
          again,
          el("span", { class: "note", text: "Replaces the stored " + frozen.red_failures +
            " of " + frozen.red_runs + " red result. Scripts and CI can still freeze again." })
        ]));
      }
    }
    return wrap;
  }
  // A long explanation, one click away in the plain view.
  function whyDisclosure(summary, text) {
    if (!text) return null;
    return el("details", { class: "why" }, [
      el("summary", { text: summary }),
      el("p", { text: text })
    ]);
  }
  function diffBlock(fix) {
    var lines = String(fix.diff || "").split("\n");
    var pre = el("pre", { class: "diffview" }, lines.map(function (line) {
      var cls = /^\+(?!\+\+)/.test(line) ? "add" : (/^-(?!--)/.test(line) ? "del" : "");
      return el("span", { class: cls, text: line + "\n" });
    }));
    return el("div", { class: "box", style: "margin-top:14px" }, [
      el("h3", { text: "The fix, as a real commit" }),
      pre,
      el("p", { class: "note", text: "Commit " + shortSha(fix.sha) + ". See it yourself: " +
        "run git show " + shortSha(fix.sha) + (fix.repo ? " in " + fix.repo : " in the demo app folder") + "." })
    ]);
  }

  // ---- the guide ------------------------------------------------------------------------
  async function loadGuide() {
    if (DEMO) { guide = await recordedGuide(); return guide; }
    if (!token) { guide = null; return null; }
    try { guide = await adminApi("/guide"); } catch (e) { guide = null; }
    if (guide && guide.available && guide.current === "run" && !runnerReady(runner)) {
      checkRunner();
    }
    return guide;
  }
  // The runner check spawns node and the browser probe (several seconds). The page renders
  // without it, says it is checking, and re-renders when the answer arrives.
  function checkRunner() {
    if (runnerChecking) return;
    runnerChecking = true;
    adminApi("/demo/runner")
      .then(function (r) { runner = r; }, function () { runner = null; })
      .then(function () {
        runnerChecking = false;
        if (runner && runner.checking && runnerRepolls < 15) {
          // The host has not finished looking for the browser yet. Ask again shortly.
          runnerRepolls += 1;
          setTimeout(checkRunner, 2000);
        } else if (runner && runner.checking) {
          // The re-poll budget is spent. Stop saying "checking" and fall through to the
          // normal not-ready step, which offers the install, rather than waiting forever.
          runner = Object.assign({}, runner, { checking: false });
        } else {
          runnerRepolls = 0;
        }
        if (busy) return;
        if (guideOnPage()) openShape(currentShapeId, { fromHash: true, refresh: true });
        else { renderNav(); attachGuide(); }
      });
  }
  // The hosted sample console has no runner and no repo: the guide walks the recorded
  // example instead, and each button opens what is already in the dataset.
  async function recordedGuide() {
    var list = lastShapes;
    if (!list.length) {
      try { list = (await api("/shapes")).shapes || []; } catch (e) { list = []; }
    }
    var pick = list.filter(function (s) { return s.stage === "fixed"; })[0] || list[0];
    if (!pick) return null;
    return { available: true, recorded: true, shape_id: pick.shape_id,
             trace_id: pick.representative_trace_id, current: null,
             steps: STEP_IDS.map(function (sid) { return { id: sid, done: false, detail: "" }; }) };
  }
  function guideOn() { return !!(guide && guide.available); }
  function guideKey() {
    return DEMO ? "sample" : "demo_" + hash32(String((guide || {}).folder || "")).toString(36);
  }
  function guideMode() {
    if (pref("guide_closed_" + guideKey(), false)) return "closed";
    return pref("guide_min_" + guideKey(), false) ? "min" : "open";
  }
  function setGuideMode(mode) {
    setPref("guide_closed_" + guideKey(), mode === "closed");
    setPref("guide_min_" + guideKey(), mode === "min");
  }
  // Folded for this page only: on a narrow screen the open guide is a sheet over the bottom
  // half, so a page that has just shown its answer folds it to the chip. The saved choice is
  // untouched; the next page mounts with it, and Show unfolds it at once.
  var guideFolded = false;
  function shownGuideMode() {
    var m = guideMode();
    return guideFolded && m === "open" ? "min" : m;
  }
  function narrowScreen() {
    return !!(window.matchMedia && window.matchMedia("(max-width: 900px)").matches);
  }
  function foldGuideForAnswer() {
    if (!narrowScreen() || guideMode() !== "open" || guideFolded) return;
    guideFolded = true;
    attachGuide();
  }
  function guideSteps(state) {
    var steps = (state.steps || []).map(function (s) {
      return { id: s.id, done: !!s.done, detail: s.detail || "" };
    });
    // Step 4 is the only one this browser decides: the proof was downloaded here.
    var proof = steps[3], fix = steps[2];
    if (!state.recorded && proof && fix && state.trace_id) {
      proof.done = fix.done && pref("guide_proof_" + state.trace_id, false);
    }
    return steps;
  }
  function guideDoneCount(state) {
    return guideSteps(state).filter(function (s) { return s.done; }).length;
  }
  function guideOnPage() {
    return !!(currentShapeId && pageTrace && guide && guide.trace_id &&
              (pageTrace.id === guide.trace_id ||
               ((pageShape || {}).trace_ids || []).indexOf(guide.trace_id) >= 0));
  }
  async function openGuideTrace(tab) {
    if (guide && guide.shape_id) return openShape(guide.shape_id, { tab: tab });
    var list = lastShapes;
    if (!list.length) {
      try { list = (await api("/shapes")).shapes || []; } catch (e) { list = []; }
    }
    var hit = list.filter(function (s) {
      return s.representative_trace_id === guide.trace_id ||
             (s.trace_ids || []).indexOf(guide.trace_id) >= 0;
    })[0];
    if (hit) openShape(hit.shape_id, { tab: tab });
  }
  function reopenGuide() {
    guideFolded = false;
    setGuideMode("open");
    attachGuide();
    var first = document.querySelector("#guide button");
    if (first) first.focus();
  }

  // The current step's card: one sentence, and the page's own next action when the guide's
  // failure is on screen. Anywhere else the button takes you there first.
  function stepCard(step) {
    var copy = GUIDE_STEPS[step.id];
    var kids = [el("p", { text: copy.card })];
    var act = null;
    if (step.id === "bug" && !guide.trace_id) {
      kids.push(el("p", { class: "gd-small", text: "The demo report has not arrived yet. " +
        "Turn on Technical and press Start the demo over to load it again." }));
    } else if (guideOnPage() && pageNext) {
      act = pageNext;
    } else {
      act = { id: "open", label: "Open the failure", run: function () { openGuideTrace(); } };
    }
    if (act && act.label) kids.push(actionButton(act, "primary"));
    else if (act && !act.label) {
      kids.push(el("p", { class: "out " + (act.tone === undefined ? "warn" : act.tone),
                          role: "status", text: act.why || "" }));
    }
    if (step.id === "run" && runnerChecking) {
      kids.push(el("p", { class: "gd-small", text: "The first run installs the test browser, " +
        "about 150 MB, once. You'll be asked first." }));
    }
    var mine = { run: ["freeze", "install"], fix: ["fix", "verify"], proof: ["proof"] }[step.id] || [];
    if (lastAct && mine.indexOf(lastAct) >= 0 && outcome[lastAct]) {
      kids.push(el("p", { class: "out " + outcome[lastAct].tone, role: "status",
                          text: outcome[lastAct].text }));
    }
    if (step.id === "fix" && demoFix && demoFix.trace === guide.trace_id && demoFix.sha &&
        lastAct !== "fix") {
      kids.push(el("p", { class: "gd-small", text: "Commit " + shortSha(demoFix.sha) +
        " is in the demo app. See it with git show " + shortSha(demoFix.sha) + "." }));
    }
    return el("div", { class: "gd-card" }, kids);
  }
  function recordedButton(step) {
    var spec = {
      bug: ["Open the failure", null], run: ["See the test runs", "verify"],
      fix: ["See the verified fix", "verify"], proof: ["See the signed record", "attest"]
    }[step.id];
    return el("button", { class: "ghost", text: spec[0],
                          onclick: function () { openGuideTrace(spec[1]); } });
  }
  // The offline check, runnable from wherever the browser saved fixproof.json: the policy is
  // named by its full path in the demo folder. `npx` because a person who started the demo
  // with npx has no `stepstitch` on their PATH.
  function proofCommand(folder) {
    var dir = String(folder || "").replace(/[\\\/]+$/, "");
    var sep = dir.indexOf("\\") >= 0 ? "\\" : "/";
    var policy = dir ? dir + sep + "proof-policy.json" : "<demo folder>/proof-policy.json";
    return 'npx stepstitch proof verify fixproof.json --policy "' + policy + '"';
  }
  function finishBlock(state) {
    var command = proofCommand(state.folder);
    // DOM order puts "Set up my app" first, so the guide's primary is still the first focus
    // stop after the page title; the fo-N classes draw the command above it.
    return el("div", { class: "gd-finish" }, [
      el("div", { class: "gd-choice fo-5" }, [
        el("button", { class: "primary", "data-act": "setup", text: "Set up my app",
                       onclick: function () { go("setup"); } }),
        el("b", { text: "Connect your app" }),
        el("span", { text: "Catch real bugs from your users." })
      ]),
      el("div", { class: "gd-choice fo-6" }, [
        el("button", { class: "ghost", text: "Connect an agent",
                       onclick: function () { go("agents"); } }),
        el("b", { text: "Connect your coding agent" }),
        el("span", { text: "It reads the evidence, and can't grade its own fix." })
      ]),
      el("button", { class: "link fo-7", text: "Close the guide. You can reopen it from the " +
                     "sidebar.",
                     onclick: function () { setGuideMode("closed"); attachGuide(); renderNav(); } }),
      el("p", { class: "fo-1", text: "Check the proof offline. In the folder where " +
        "fixproof.json was saved (usually Downloads), run:" }),
      el("div", { class: "cmd fo-2" }, [
        el("code", { text: command }),
        copyBtn(function () { return command; }, "Copy")
      ]),
      el("p", { class: "gd-small fo-3", text: "It checks the signature, the commit, and both " +
        "test results. The same check can run in your merge gate, with your own key." }),
      el("h2", { class: "gd-next fo-4", text: "You've seen the whole loop. What next?" })
    ]);
  }

  // The guide panel. DOM order puts the current step's button first (it is the first focus
  // stop after the page title, where the panel is mounted); CSS order draws the header and
  // the progress bar above it.
  function renderGuide(state) {
    var steps = guideSteps(state);
    var doneN = steps.filter(function (s) { return s.done; }).length;
    var cur = state.recorded ? null : steps.filter(function (s) { return !s.done; })[0] || null;
    var count = state.recorded ? "Recorded example" : doneN + " of 4";
    if (shownGuideMode() === "min") {
      return el("aside", { class: "guide-dock min", "aria-label": "Getting started" }, [
        el("button", { class: "gd-min", onclick: reopenGuide }, [
          el("b", { text: "Getting started" }),
          el("span", { text: count }),
          el("span", { class: "gd-show", text: "Show" })
        ])
      ]);
    }
    var list = el("ol", { class: "gd-steps" }, steps.map(function (s, i) {
      var copy = GUIDE_STEPS[s.id];
      var isCur = !!cur && s.id === cur.id;
      var body = [el("span", { class: "gt", text: copy.title })];
      if (state.recorded) {
        // The command never breaks at its hyphens.
        body.push(el("small", {}, [RECORDED_LABEL.split("npx ")[0],
                                   el("code", { class: "nowrap", text: "npx stepstitch start --demo" })]));
        body.push(recordedButton(s));
      } else if (isCur) {
        body.push(stepCard(s));
      } else {
        var doneText = s.id === "run" && s.detail ? s.detail + ", as it should."
                     : (s.id === "fix" && s.detail ? s.detail : copy.done);
        body.push(el("small", { text: s.done ? doneText : copy.todo }));
      }
      return el("li", { class: "gd-step" + (s.done ? " d" : "") + (isCur ? " c" : ""),
                        "aria-current": isCur ? "step" : null }, [
        el("span", { class: "ic", "aria-hidden": "true", text: s.done ? "✓" : String(i + 1) }),
        el("div", { class: "gb" }, body)
      ]);
    }));
    var kids = [list];
    if (!state.recorded && !cur) kids.push(finishBlock(state));
    kids.push(el("div", { class: "gd-prog", "aria-hidden": "true" }, steps.map(function (s) {
      return el("i", { class: s.done ? "d" : (cur && s.id === cur.id ? "c" : "") });
    })));
    kids.push(el("div", { class: "gd-head" }, [
      el("h2", { text: "Getting started" }),
      el("span", { class: "gd-count", text: count }),
      el("button", { class: "gd-hide", text: "Hide", "aria-label": "Hide the guide",
                     onclick: function () { setGuideMode("min"); attachGuide(); } })
    ]));
    var left = 0;
    steps.forEach(function (s) { if (!s.done) left += STEP_MINUTES[s.id] || 0; });
    var foot = [el("span", { text: state.recorded || !cur ? ""
      : "About " + Math.max(1, Math.round(left)) + (Math.round(left) > 1 ? " minutes" : " minute") +
        " left" })];
    if (tech && !state.recorded) {
      foot.push(el("button", { class: "link", "data-act": "reset", text: "Start the demo over",
                               onclick: actReset }));
    }
    kids.push(el("div", { class: "gd-foot" }, foot));
    return el("aside", { class: "guide-dock", "aria-label": "Getting started" }, kids);
  }

  // Docks the guide into whatever is on screen: into the page's .guide-slot (right after its
  // title) when it has one, else at its end. Placement is CSS (fixed right, or a bottom
  // sheet under 900px), so DOM position only decides the focus order.
  function attachGuide() {
    var old = document.getElementById("guide");
    if (old && old.parentNode) old.parentNode.removeChild(old);
    viewEl.classList.remove("guided");
    viewEl.classList.remove("guided-min");
    if (!guideOn() || !token || guideMode() === "closed") return;
    var page = viewEl.firstChild;
    if (!page) return;
    var node = renderGuide(guide);
    node.id = "guide";
    (viewEl.querySelector(".guide-slot") || page).appendChild(node);
    viewEl.classList.add(shownGuideMode() === "open" ? "guided" : "guided-min");
    syncGuideTop();
  }
  function syncGuideTop() {
    var bar = document.querySelector(".topbar");
    if (!bar) return;
    document.documentElement.style.setProperty("--guide-top",
      Math.max(0, Math.round(bar.getBoundingClientRect().bottom)) + "px");
  }
  window.addEventListener("resize", syncGuideTop);

  // ---- the first screen (screen A) ------------------------------------------------------
  // An empty host opens on two choices. "Set up my app" opens the Setup page (screen E).
  function firstScreen(status) {
    var s = status || {};
    var command = "npx stepstitch start --demo";
    return el("div", { class: "detail first" }, [
      el("h1", { text: s.local_mode ? "StepStitch is running on this machine"
                                    : "StepStitch is running on this host" }),
      el("div", { class: "guide-slot" }),
      el("p", { class: "lede", text: "It turns a bug a customer hit into a test that fails the " +
        "same way, then proves the fix. Start with the demo, or connect your own app." }),
      el("div", { class: "choose" }, [
        el("section", { class: "choice pick" }, [
          el("h2", { text: "See it work in five minutes" }),
          el("p", { text: "A small bank app with a real bug. Run its test, apply the fix, and " +
                          "check the signed proof." }),
          el("div", { class: "cmd" }, [
            el("code", {}, [el("span", { class: "prompt", "aria-hidden": "true", text: "$ " }),
                            document.createTextNode("npx stepstitch start --demo")]),
            copyBtn(function () { return command; }, "Copy")
          ]),
          el("p", { class: "note", text: "Run it in a terminal. The demo keeps its own store, " +
                                          "so this one stays as it is." })
        ]),
        el("section", { class: "choice" }, [
          el("h2", { text: "Connect your own app" }),
          el("p", { text: "Add the tracker to a Next.js, Express or plain web app, and send " +
                          "your first report." }),
          el("div", { class: "row-actions" }, [
            el("button", { class: "primary", text: "Set up my app",
                           onclick: function () { go("setup"); } })
          ])
        ])
      ]),
      el("p", { class: "note", style: "margin-top:22px", text: "Nothing in this console can " +
        "send data to another system or delete evidence." })
    ]);
  }
  // ---- end of the guide section -------------------------------------------------------------

  // ---- needs you (screen F) ----------------------------------------------------------------
  // The landing view: open failures grouped by the next thing a person has to do, in the
  // order metrics.GROUP_ORDER fixes. The groups and the three header numbers come from the
  // `overview` block on /shapes (metrics.needs_you and metrics.headline, tested there), never
  // re-derived here. Each row has one button, and it runs the failure page's own next action
  // (nextAction), so the two cannot disagree. StepStitch dispatches nothing: a quick action
  // (copy for an agent, download the test) happens in place; anything longer opens the
  // failure page and carries on there, where its result shows.
  var NEEDS_GROUPS = [
    // Its rows say which proof failed: the hidden check, a test change, or a still-red test.
    { id: "proof_failed", title: "Fix failed its proof", tone: "bad",
      line: "A fix was tried, and it did not pass its proof." },
    { id: "ready_for_fix", title: "Ready for a fix", tone: "acc",
      line: "Test fails " + MIN_RED_RUNS + " of " + MIN_RED_RUNS +
            ". Hand to a developer or an agent." },
    { id: "needs_setting", title: "Needs one setting", tone: "warn",
      line: "The test can't run yet." },
    { id: "waiting_first_run", title: "Waiting for the first run", tone: "",
      line: "The test is written. Nothing has run it yet." }
  ];
  // The server's action key -> the button. Each label is the one the failure page shows as
  // its primary for that state.
  var NEEDS_ACTIONS = {
    review_fix: { label: "Review the fix" },
    copy_for_agent: { label: "Copy for agent" },
    add_setting: { label: "Add the value" },
    run_test: { label: "Run the test 5 times",
                // A host that runs no tests itself hands the test over instead.
                elsewhere: { label: "Download .spec.ts" } }
  };
  // Next actions that finish in a moment and need no page of their own.
  var QUICK_ACTS = { agent: 1, spec: 1 };

  function needsAction(key) {
    var a = NEEDS_ACTIONS[key] || NEEDS_ACTIONS.run_test;
    var local = !DEMO && !!(lastStatus && lastStatus.local_mode);
    return a.elsewhere && !local ? a.elsewhere : a;
  }
  function noteOverview(ov) {
    if (!ov || !ov.headline) return;
    lastOverview = ov;
    var ct = document.getElementById("needsct");
    if (ct) ct.textContent = needsCount();
  }
  // The count is the Engineering queue's: under another role the entry is renamed, so it
  // carries no number ("Security 4" would read as four security items).
  function needsCount() {
    if (currentRole() !== "engineering") return "";
    var h = lastOverview && lastOverview.headline;
    return h && typeof h.need_you === "number" ? String(h.need_you) : "";
  }

  // The "needs" route: the chosen role's front page. It reads /shapes once (for the chosen
  // app when a filter is on) and hands the overview and the failures to that role's page.
  // No prototype: an app id such as "__proto__" or "toString" is only an id.
  var knownApps = Object.create(null);   // app id -> the name to show; the filter's chips
  var frontShapes = [];    // the failures on screen, for a row's button
  function noteApps(shapes) {
    (shapes || []).forEach(function (s) {
      (s.apps || []).forEach(function (a) { if (a && a.id) knownApps[a.id] = appName(a); });
    });
  }

  // Engineering and Leadership can narrow to one app, with chips to show and clear it. Support
  // and Security have no chip, so they never use the remembered choice: a page that is
  // narrowed with nothing to say so would read as the whole host.
  var FILTERED_ROLES = ["engineering", "leadership"];
  function frontFilter(role) {
    return FILTERED_ROLES.indexOf(role) >= 0 ? appFilter() : null;
  }
  var sawWholeHost = false;   // the sidebar count and the palette have been filled from every app

  async function renderFrontPage() {
    var role = currentRole();
    var build = ROLE_PAGES[role];
    var ticket = viewTicket("needs");
    if (!build) { mount(rolePending(role), ticket); restoreFocus(viewEl); return; }
    mountLoading(skeleton("board"), ticket);
    var app = frontFilter(role);
    var data, status, page;
    try {
      var path = app ? "/shapes?app=" + encodeURIComponent(app) : "/shapes";
      // The leadership page also chooses how many weeks to cover.
      if (role === "leadership") path += (app ? "&" : "?") + "weeks=" + weeksChoice();
      try { data = await api(path); }
      catch (e) {
        // A filtered read that fails must not trap the person in the filter.
        if (!app) throw e;
        return mount(el("div", { class: "detail ny" }, [roleBar(), fail(e),
          el("div", { class: "row-actions" }, [
            el("button", { class: "ghost", text: "Show all apps",
                           onclick: function () { setAppFilter(null); go("needs"); } })])]),
          ticket);
      }
      if (app && !sawWholeHost) {
        // A remembered filter on a fresh page: the other apps' chips, the sidebar count and the
        // palette all describe the whole host, so they come from the whole list.
        var all = await api("/shapes").catch(function () { return null; });
        if (all) {
          noteApps(all.shapes);
          lastShapes = all.shapes || [];
          noteOverview(all.overview);
          sawWholeHost = true;
          renderStageNav();
        }
      }
      status = await adminApi("/status").catch(function () { return lastStatus || {}; });
      lastStatus = status;
      if (guideReady) await guideReady;
      var shapes = data.shapes || [];
      noteApps(shapes);
      // The sidebar's counts and the palette describe the whole host, never one app of it.
      if (!app) {
        lastShapes = shapes; noteOverview(data.overview); sawWholeHost = true; renderStageNav();
      }
      frontShapes = shapes;
      page = await build(data.overview || {}, shapes);
    } catch (e) { return mount(fail(e), ticket); }
    if (current !== "needs" || currentShapeId || role !== currentRole() ||
        app !== frontFilter(role) || stale(ticket)) return;   // the person moved on
    mount(page, ticket);
    restoreFocus(viewEl);
  }

  // A link is a pointer: its label is text, and its address is a real link only when safeUrl
  // accepts it. The console never fetches it.
  var LINK_KIND = { pull_request: "Pull request", ticket: "Ticket", ci_run: "CI run",
                    other: "Link" };
  var LINK_STATUS = {
    open: { text: "Open", tone: "" },
    claimed_fixed: { text: "Claimed fixed", tone: "warn" },
    closed: { text: "Closed", tone: "" }
  };
  function linkLine(link) {
    var kind = LINK_KIND[link.kind] || LINK_KIND.other;
    var label = String(link.label || kind);
    var anchor = extLink(link.url, label);
    if (anchor) anchor.setAttribute("aria-label", label + " (opens in a new tab)");
    return el("span", { class: "ny-link" }, [kind + ": ", anchor || label]);
  }

  // "40 min", "2 h", "1 day": how long a failure has been waiting. Nothing when the host
  // holds no time for it.
  function waitingText(iso, nowMs) {
    var t = parseWhen(iso);
    if (t === null || t > nowMs) return "";   // a time that has not come yet is not a wait
    var mins = Math.max(1, Math.floor((nowMs - t) / 60000));
    if (mins < 60) return mins + " min";
    var hours = Math.floor(mins / 60);
    if (hours < 24) return hours + " h";
    var days = Math.floor(hours / 24);
    return days + (days === 1 ? " day" : " days");
  }
  // A time the host wrote without a zone is UTC, as the host reads it.
  function parseWhen(iso) {
    if (!iso) return null;
    var raw = String(iso).replace(" ", "T");
    if (!(/(Z|[+-]\d\d:?\d\d)$/i).test(raw)) raw += "Z";
    var t = Date.parse(raw);
    return isNaN(t) ? null : t;
  }
  // The hosted sample was recorded at one moment, so "2 h ago" would be false there.
  function sinceText(iso) {
    var t = parseWhen(iso);
    return t === null ? "" : "since " + new Date(t).toLocaleDateString(undefined,
      { day: "numeric", month: "short", timeZone: "UTC" });
  }
  // The median as a person says it: minutes, hours, or days.
  function hoursText(h) {
    function one(x) { return String(Math.round(x * 10) / 10); }
    function plural(x, unit) { return one(x) + " " + unit + (one(x) === "1" ? "" : "s"); }
    if (h < 1) return Math.round(h * 60) + " min";
    if (h < 24) return plural(h, "hour");
    return plural(h / 24, "day");
  }
  // Fixes somebody says they made and nobody has proven. The host counts every one that is
  // open now, from any week, so the note says it is not part of the week's figure.
  function claimedNote(n) {
    return n + " claimed fixed, not proven yet, from any week";
  }
  // An app shows by the name the host holds for it, and by its id when it holds none.
  function appName(a) {
    return (a && (a.name || a.id)) ? String(a.name || a.id) : "";
  }

  // The tiles under the title. A number the host cannot back is not shown: a missing or null
  // value hides its tile or note, and is never drawn as 0 or a dash.
  function engineeringTiles(h, filtered) {
    var tiles = [];
    function has(x) { return typeof x === "number" && isFinite(x); }
    if (has(h.need_you)) tiles.push({ key: "need", value: String(h.need_you),
                                       label: h.need_you === 1 ? "needs you" : "need you",
                                       note: null });
    if (has(h.proven_7d)) {
      tiles.push({ key: "proven", value: String(h.proven_7d), label: "proven fixed this week",
                   note: has(h.claimed_unproven) && h.claimed_unproven > 0
                     ? claimedNote(h.claimed_unproven) : null });
    }
    if (has(h.median_report_to_proven_hours)) {
      var n = h.proven_first_7d;
      tiles.push({ key: "median", value: hoursText(h.median_report_to_proven_hours),
                   label: "median report to proven fix",
                   note: has(n) && n > 0 ? "over " + n + (n === 1 ? " failure" : " failures") +
                                           " first proven this week" : null });
    }
    if (has(h.people_open)) {
      tiles.push({ key: "reports", value: h.people_open.toLocaleString(),
                   label: h.people_open === 1 ? "report in open failures"
                                              : "reports in open failures",
                   note: filtered ? "Includes reports from other apps" : null });
    }
    return tiles;
  }

  // The app filter: "All apps" and one button per app the host has seen, the chosen one
  // pressed. It narrows the failures to those with at least one report from that app.
  function engineeringFilter() {
    var cur = appFilter();
    var ids = Object.keys(knownApps);
    if (cur && ids.indexOf(cur) < 0) ids.push(cur);
    if (ids.length < 2 && !cur) return null;
    ids.sort(function (x, y) {
      var a = knownApps[x] || x, b = knownApps[y] || y;
      return a < b ? -1 : a > b ? 1 : 0;
    });
    function chip(id, label) {
      return el("button", { class: "afchip", "data-key": id || "", "aria-pressed": String(cur === id),
                            text: label,
                            onclick: function () {
                              if (cur === id) return;
                              setAppFilter(id);
                              pendingFocus = { sel: ".afchip", key: id || "" };
                              go("needs");
                            } });
    }
    return el("div", { class: "afilter", role: "group", "aria-label": "Filter by app" },
              [chip(null, "All apps")].concat(ids.map(function (id) {
                return chip(id, knownApps[id] || id);
              })));
  }

  // ---- Engineering: the queue ----
  function renderEngineering(overview, shapes) {
    var filter = appFilter();
    if (!shapes.length && !filter) return firstScreen(lastStatus || {});
    var headline = overview.headline || {};
    var groups = overview.needs_you || [];
    var byId = {};
    shapes.forEach(function (s) { byId[s.shape_id] = s; });
    var n = typeof headline.need_you === "number" ? headline.need_you : 0;
    var tiles = engineeringTiles(headline, !!filter);
    var sub = "Grouped by what to do next, with the newest fix attempt beside each one.";
    if (filter) {
      sub += " Showing failures with at least one report from " +
             (knownApps[filter] || filter) + ". Report counts include every app.";
    }

    var root = el("div", { class: "detail ny" }, [
      roleBar(),
      el("header", { class: "ny-top" }, [
        el("h1", {}, n
          ? [el("b", { text: String(n) }), document.createTextNode(n === 1 ? " failure needs you"
                                                                            : " failures need you")]
          : ["Nothing needs you"]),
        el("div", { class: "guide-slot" }),
        el("p", { class: "ny-sub", text: sub })
      ]),
      tiles.length ? el("ul", { class: "ny-stats ny-kpis" }, tiles.map(function (t) {
        return el("li", { class: "ny-kpi" }, [
          el("b", { text: t.value }), el("span", { text: t.label }),
          t.note ? el("small", { text: t.note }) : null
        ]);
      })) : null,
      engineeringFilter()
    ]);
    // The hosted sample console: its proven fix needs nobody, so it is not in a group. Lead
    // with it, so a visitor sees the whole loop before the queue.
    var provenShape = DEMO ? shapes.filter(function (s) { return s.stage === "fixed"; })[0]
                           : null;
    if (provenShape) root.appendChild(provenLead(provenShape));
    if (!n) {
      root.appendChild(el("div", { class: "ny-empty" }, [
        el("p", { text: filter && !shapes.length
          ? "No failure has a report from this app yet."
          : "No open failure is waiting on a person right now." }),
        el("div", { class: "row-actions" }, [
          el("button", { class: "ghost", text: "See all failures",
                         onclick: function () { go("board"); } }),
          el("button", { class: "ghost", text: "See trends",
                         onclick: function () { go("trends"); } })
        ])
      ]));
      return root;
    }
    NEEDS_GROUPS.forEach(function (g) {
      var hit = groups.filter(function (x) { return x.group === g.id; })[0];
      if (hit && (hit.items || []).length) root.appendChild(needsGroup(g, hit.items, byId));
    });
    return root;
  }

  function provenLead(shape) {
    var open = function () { openShape(shape.shape_id, { tab: "verify", then: "focus" }); };
    return el("section", { class: "ny-lead", "aria-labelledby": "ny-lead-h" }, [
      el("div", { class: "ny-lead-text" }, [
        el("p", { class: "ny-lead-k", text: "Recorded example" }),
        el("h2", { id: "ny-lead-h", text: "See a fix proven end to end" }),
        el("p", { text: headlineFor(shape) + ". The test failed before the fix and passed " +
                        "after it, and the hidden check agreed." })
      ]),
      el("button", { class: "primary", text: "See the proof", onclick: open })
    ]);
  }

  function needsGroup(g, items, byId) {
    var headId = "ny-" + g.id;
    return el("section", { class: "ny-group" + (g.tone ? " t-" + g.tone : ""),
                           "aria-labelledby": headId }, [
      el("div", { class: "ny-gh" }, [
        el("h2", { id: headId }, [el("span", { class: "ny-dot", "aria-hidden": "true" }),
                                  g.title]),
        el("span", { class: "ny-ct", text: String(items.length),
                     "aria-label": items.length === 1 ? "1 failure" : items.length + " failures" }),
        el("p", { text: g.line })
      ]),
      el("ul", { class: "ny-rows" }, items.map(function (item) {
        return needsRow(g, item, byId[item.shape_id]);
      }))
    ]);
  }

  // One row: the failure, why it is here and which apps it came from, its newest fix attempt,
  // how long it has waited, one button.
  var PROOF_PILL = { held_out_failed: VOCAB.held_out_failed, tests_modified: "Changed the tests",
                     not_fixed: "Still fails after the fix" };
  function needsRow(g, item, shape) {
    var a = needsAction(item.action);
    var title = shape ? headlineFor(shape) : (item.title || "Untitled failure");
    var why = el("span", { class: "ny-why", text: needsWhy(g.id, item) });
    var btn = el("button", { class: g.id === "ready_for_fix" ? "primary" : "ghost",
                             text: a.label });
    btn.onclick = function () { runNeedsAction(item, btn); };
    // A kept failure still counts the reports from its other apps; with a filter on, say so.
    var reports = item.people || 0;
    var filtered = !!appFilter();
    var reportsText = filtered
      ? (reports === 1 ? "1 report in this failure"
                       : reports.toLocaleString() + " reports in this failure")
      : (reports === 1 ? "1 report" : reports.toLocaleString() + " reports");
    var names = (item.apps || []).map(appName).filter(Boolean);
    var meta = (names.length ? names.join(", ") + " \u00b7 " : "") + reportsText;
    // The newest fix attempt. A proof that failed is the headline of its group, so it leads.
    var link = item.newest_link;
    var pill = g.id === "proof_failed"
      ? { text: PROOF_PILL[item.proof] || "Failed its proof", tone: "bad" }
      : link ? (LINK_STATUS[link.status] || { text: "Linked", tone: "" })
             : { text: "No link yet", tone: "" };
    var waited = item.waiting_since
      ? (DEMO ? sinceText(item.waiting_since) : waitingText(item.waiting_since, Date.now()))
      : "";
    return el("li", { class: "ny-row" }, [
      el("div", { class: "ny-main" }, [
        el("button", { class: "ny-title" + (tech ? " mono" : ""), text: title, title: title,
                       onclick: function () { openShape(item.shape_id); } }),
        why,
        el("span", { class: "ny-meta", text: meta })
      ]),
      el("div", { class: "ny-fix" }, [
        el("span", { class: "pill" + (pill.tone ? " " + pill.tone : ""), text: pill.text }),
        link ? linkLine(link) : null
      ]),
      el("span", { class: "ny-wait" }, waited ? [el("small", { text: "Waiting" }), waited] : []),
      btn
    ]);
  }

  // The row's one-line reason, from the facts the server puts on each item (metrics.needs_you:
  // red counts, the hidden check, the proof that failed, the first blocker in plain words).
  // No row's execution is read to say it.
  var STAGE_WHY = {
    reproduced: "Fails as reported in CI, not run here yet",
    known_shape: "Seen before, not run here yet",
    repro_invalid: "The test passed before the fix, so it needs fixing",
    fix_failed: "A fix was tried and the test still fails"
  };
  function needsWhy(group, item) {
    var i = item || {};
    var counts = typeof i.red_runs === "number" && typeof i.red_failures === "number";
    if (group === "proof_failed") {
      return { held_out_failed: "Visible test passed, hidden check failed",
               tests_modified: "The fix changed the tests that judge it",
               not_fixed: "A fix was tried and the test still fails" }[i.proof] ||
             "A fix was tried and did not pass its proof";
    }
    if (group === "ready_for_fix") {
      return (counts ? "Failed " + i.red_failures + " of " + i.red_runs : "Fails every run") +
             (i.held_out_check === "armed" ? ", hidden check armed" : "");
    }
    if (group === "needs_setting") {
      var b = i.blocker || {};
      var name = (b.names || [])[0];
      if (b.field === "route_params" && name) {
        return "No value for :" + name + (i.route ? " in " + i.route : "");
      }
      if (b.field === "base_url") return "No address for your app yet";
      if (b.field === "input_values" && name) return "No test value for " + name;
      if (b.field === "auth") return "No sign-in file for tests";
      return b.sentence || "The test can't run yet";
    }
    if (counts && i.red_failures !== i.red_runs) {
      return "Failed " + i.red_failures + " of " + i.red_runs + ", not every run";
    }
    if (counts) return "Ran, but did not fail as reported yet";
    return STAGE_WHY[i.stage] || "Test written, not run yet";
  }

  // A row's button: the failure page's next action for this failure, read fresh.
  async function runNeedsAction(item, button) {
    var shape = frontShapes.filter(function (s) { return s.shape_id === item.shape_id; })[0];
    var traceId = shape && shape.representative_trace_id;
    if (button.disabled) return;          // already on its way
    if (!traceId) return openShape(item.shape_id);
    button.disabled = true;
    // null, never {}: an empty state would read as "not run yet" and offer a second run.
    var ex = await adminApi("/session/" + traceId + "/execution")
      .catch(function () { return null; });
    button.disabled = false;
    // Unread: open the failure page, which reads it again (and says so if it still can't).
    if (!ex) return openShape(item.shape_id, { then: "focus" });
    var trace = { id: traceId, execution: ex };
    var act = nextAction(trace, refereeOf(trace), verifiedFix(trace), { fromList: true });
    if (QUICK_ACTS[act.id] && act.label && act.run) return act.run(button);
    // The failure page reuses the execution just read rather than reading it again.
    return openShape(item.shape_id, { tab: act.id === "review-fix" ? "verify" : null,
                                      then: act.id === "freeze" ? "run" : "focus",
                                      execution: ex });
  }
  // ---- end of the needs-you section ---------------------------------------------------------

  // ---- role pages: shared ----
  // The frame every role page shares: the switch for narrow screens, the title and one line
  // under it. It has no guide slot: the guide's steps are for the engineer's loop, and on a
  // phone its sheet would sit over the answer. A page puts at most one primary action in its
  // body.
  function rolePage(title, sub, kids) {
    return el("div", { class: "detail ny" }, [
      roleBar(),
      el("header", { class: "ny-top" }, [
        el("h1", { text: title }),
        sub ? el("p", { class: "ny-sub", text: sub }) : null
      ])
    ].concat(kids || []));
  }
  function isCount(x) { return typeof x === "number" && isFinite(x); }
  // When something happened, in the words of where the page runs: "20 min ago" on a host, a
  // date on the hosted sample, whose clock stopped when it was recorded.
  function whenText(iso, nowMs) {
    var t = parseWhen(iso);
    if (t === null) return "";
    if (DEMO) {
      return new Date(t).toLocaleDateString(undefined,
        { day: "numeric", month: "short", timeZone: "UTC" });
    }
    var now = nowMs === undefined ? Date.now() : nowMs;
    if (t <= now && now - t < 60000) return "just now";
    var waited = waitingText(iso, now);
    return waited ? waited + " ago" : "";   // a time that has not come yet is not "ago"
  }
  // Tiles: [{ value, label, note }], a note being one line or a list of lines.
  function tileList(tiles) {
    return el("ul", { class: "ny-stats ny-kpis" }, tiles.map(function (t) {
      var notes = t.note ? (Array.isArray(t.note) ? t.note : [t.note]) : [];
      return el("li", { class: "ny-kpi" }, [
        el("b", { class: String(t.value).length > 12 ? "long" : "", text: t.value }),
        el("span", { text: t.label })
      ].concat(notes.map(function (n) { return el("small", { text: n }); })));
    }));
  }
  // A titled card: a header line (the title, and a few words on the right), then the body.
  function rvCard(title, aside, body, headingProps) {
    return el("section", { class: "rv-card" }, [
      el("div", { class: "rv-ch" }, [
        el("h2", headingProps || {}, [title]),
        aside ? el("span", { text: aside }) : null
      ])
    ].concat(body));
  }
  // ---- end of role page helpers ----

  // ---- Support ----
  // Where is one customer's report? The reference is the report's id, which the app showed
  // the customer. The page reads the report's status, the failure's plain title and how many
  // other reports that failure has, and only the plain title the failures list holds. It never reads or shows a test, code, or anything the
  // reporter typed.
  var SUPPORT_STATUS = {
    received: { text: "Received", tone: "" },
    in_progress: { text: "In progress", tone: "warn" },
    fixed: { text: "Fixed and proven", tone: "ok" }
  };
  var SUPPORT_SAYS = {
    received: "We have your report and it is in the queue.",
    in_progress: "We are working on this. We will confirm when the fix has been verified.",
    fixed: "This is fixed, and the fix has been verified."
  };
  var RECENT_REPORTS = 8;
  function supportSays(status) {
    return Object.prototype.hasOwnProperty.call(SUPPORT_SAYS, status) ? SUPPORT_SAYS[status] : null;
  }
  function moreReportsText(n, atLeast) {
    var body = n === 1 ? "1 more report" : n.toLocaleString() + " more reports";
    return atLeast ? "At least " + body : body;
  }
  // The host reads the newest SHAPES_READ reports into failures, and SHAPES_WIDE on a second
  // look. A failure's count covers only the reports inside that window, so when the window is
  // full the count is a floor.
  var SHAPES_READ = 200;
  var SHAPES_WIDE = 1000;
  function windowFull(failures, limit) {
    var seen = 0;
    failures.forEach(function (f) { seen += f.occurrences || 0; });
    return seen >= limit;
  }
  // The failure a report belongs to, from the failures already read: its plain title and how
  // many other reports it has. A report in none of them has neither.
  function failureOfReport(failures, ref, limit) {
    for (var i = 0; i < failures.length; i++) {
      var f = failures[i];
      if ((f.trace_ids || []).indexOf(ref) >= 0) {
        return { title: f.plain_summary ? String(f.plain_summary) : "",
                 more: Math.max(0, (f.occurrences || 0) - 1),
                 atLeast: windowFull(failures, limit || SHAPES_READ) };
      }
    }
    return null;
  }

  // ---- Support page ----
  function supportCard(ref, st, found) {
    var meta = SUPPORT_STATUS[st.status];
    var says = supportSays(st.status);
    var when = whenText(st.updated_at);
    var rows = [
      el("dt", { text: "Status" }),
      el("dd", {}, [el("span", { class: "pill" + (meta && meta.tone ? " " + meta.tone : ""),
                                 text: meta ? meta.text : "Unknown" })])
    ];
    if (found && found.title) rows.push(el("dt", { text: "What happened" }),
                                        el("dd", { text: found.title }));
    if (found && typeof found.more === "number") {
      rows.push(el("dt", { text: "Same problem" }),
                el("dd", { text: found.more > 0 ? moreReportsText(found.more, found.atLeast)
                                                : (found.atLeast ? "No other reports found"
                                                                 : "No other reports") }));
    }
    return rvCard("Report " + ref, when ? "Last change " + when : null, [
      el("dl", { class: "rv-kv" }, rows),
      says ? el("p", { class: "rv-say" }, [el("b", { text: "What you can tell the customer: " }),
                                           says]) : null
    ]);
  }
  // The title is the failure's plain one, read only from the failures list: never the
  // trace summary's title, which can carry a status code and a route. A report in none of the
  // failures read gets a second, wider look when the first window was full. If it is still
  // in none, the card has no title line.
  async function lookupReport(ref, failures) {
    var base = "/session/" + encodeURIComponent(ref);
    var st = await api(base + "/status");
    var found = failureOfReport(failures, ref, SHAPES_READ);
    if (!found && windowFull(failures, SHAPES_READ)) {
      var wide = await api("/shapes?limit=" + SHAPES_WIDE).catch(function () { return null; });
      if (wide) found = failureOfReport(wide.shapes || [], ref, SHAPES_WIDE);
    }
    return supportCard(ref, st, found);
  }
  async function renderSupport(overview, shapes) {
    var out = el("div", { class: "rv-result", role: "status", "aria-live": "polite" });
    var input = el("input", { type: "text", class: "rv-input", id: "rv-ref", autocomplete: "off",
                              spellcheck: "false", "aria-label": "Report reference",
                              placeholder: "Report reference" });
    var latest = 0;
    function show(node) { clear(out); out.appendChild(node); }
    async function find(ref) {
      if (!ref) {
        show(el("p", { class: "muted", text: "Type the report reference first." }));
        input.focus();
        return;
      }
      var mine = ++latest;
      show(el("p", { class: "muted", text: "Looking it up…" }));
      var node;
      try { node = await lookupReport(ref, shapes); }
      catch (e) {
        node = el("p", { class: "err", text: /HTTP 404/.test(String(e && e.message))
          ? "No report has that reference. Check it and try again."
          : "Couldn't look that up. Try again." });
      }
      if (mine !== latest) return;      // a newer lookup is on its way
      show(node);
      foldGuideForAnswer();             // on a phone the open guide would cover the answer
      if (out.scrollIntoView) out.scrollIntoView({ block: "start" });
    }
    var form = el("form", { class: "rv-search", onsubmit: function (ev) {
      ev.preventDefault();
      find(input.value.trim());
    } }, [input, el("button", { class: "primary", type: "submit", text: "Find" })]);

    // The newest report of each of the newest failures, with its status and nothing else.
    var recent = shapes.filter(function (s) { return s.representative_trace_id; })
                       .slice(0, RECENT_REPORTS);
    var infos = await Promise.all(recent.map(function (s) {
      return api("/session/" + encodeURIComponent(s.representative_trace_id) + "/status")
        .catch(function () { return null; });
    }));
    var rows = recent.map(function (s, i) {
      var info = infos[i];
      var meta = info ? SUPPORT_STATUS[info.status] : null;
      var ref = s.representative_trace_id;
      return el("tr", {}, [
        el("td", {}, [el("button", { class: "ny-title", type: "button",
                                     text: s.plain_summary || "Report with no summary",
                                     onclick: function () { input.value = ref; find(ref); } })]),
        el("td", {}, [meta ? el("span", { class: "pill" + (meta.tone ? " " + meta.tone : ""),
                                          text: meta.text })
                           : el("span", { class: "muted", text: "Not available" })]),
        el("td", { class: "n rv-hide-s", text: info ? whenText(info.updated_at) : "" })
      ]);
    });
    var list = rows.length
      ? el("div", { class: "rv-scroll" }, [el("table", { class: "rv-table" }, [
          el("thead", {}, [el("tr", {}, [el("th", { text: "Report" }), el("th", { text: "Status" }),
                                         el("th", { class: "n rv-hide-s", text: "Last change" })])]),
          el("tbody", {}, rows)])])
      : el("p", { class: "rv-empty", text: "No reports yet." });
    return rolePage("Where is this customer's report?",
      "For support. No tests, no code, and nothing the customer typed.",
      [form, out, rvCard("Recent reports", "The newest report of each recent problem", [list])]);
  }
  // ---- end of Support ----

  // ---- Security ----
  // What StepStitch holds and who can reach it. Every figure is a fact the host reported: a
  // fact it did not report has no tile, and is never drawn as 0 or "none".
  var TOKEN_CAN = { none: "Nothing yet", summaries: "Read summaries and scores",
                    repros: "Read evidence", drafts: "Read evidence and ticket drafts",
                    verify: "Report results only" };
  var CONFIRM_AFTER_MS = 400;
  var AUDIT_PAGE = 500;
  var AUDIT_MAX_PAGES = 100;
  function profileText(name) {
    var s = String(name).replace(/[-_]+/g, " ").trim();
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : "";
  }
  function securityTiles(p) {
    var tiles = [];
    function text(x) { return typeof x === "string" && x.trim() ? x.trim() : ""; }
    if (isCount(p.retention_days)) {
      var every = p.purge_interval_hours;
      tiles.push({ key: "retention", label: "retention",
                   value: p.retention_days + (p.retention_days === 1 ? " day" : " days"),
                   note: isCount(every) && every > 0
                     ? "expired reports are purged " + (every === 24 ? "daily"
                                                                      : "every " + hoursText(every))
                     : null });
    }
    if (text(p.profile)) {
      tiles.push({ key: "profile", value: profileText(p.profile), label: "privacy profile",
                   note: null });
    }
    var last = p.last_report_at ? whenText(p.last_report_at) : "";
    if (last) tiles.push({ key: "last", value: last, label: "last report received", note: null });
    if (isCount(p.scrub_refusals_7d)) {
      tiles.push({ key: "refused", value: String(p.scrub_refusals_7d),
                   label: p.scrub_refusals_7d === 1 ? "report refused in the last 7 days"
                                                    : "reports refused in the last 7 days",
                   note: "by the scrub policy" });
    }
    if (text(p.service_version)) {
      tiles.push({ key: "service", value: text(p.service_version), label: "service version",
                   note: null });
    }
    if (text(p.sdk_version)) {
      tiles.push({ key: "sdk", value: text(p.sdk_version), label: "SDK version",
                   note: "newest seen in stored reports" });
    }
    return tiles;
  }
  // Where the page's lines come from. The hosted sample is a recording and keeps no audit, so
  // it never says that reading the log is recorded.
  function securityCopy() {
    return {
      sub: "For security and compliance. " + (DEMO
        ? "Recorded example: every line comes from the recorded host."
        : "Every line here is read from the running host."),
      note: "Every read and change of evidence, newest first." +
            (DEMO ? "" : " Reading the log is recorded in it too.")
    };
  }
  function lastUsedText(iso) {
    var when = iso ? whenText(iso) : "";
    return when || "No use recorded";
  }
  // Erasing one person's reports needs the host to tell people apart: with one identity there
  // is no one to erase.
  function canErase(p) { return isCount(p.distinct_users) && p.distinct_users > 1; }
  // Every page of the audit log, newest first, until the host says there is no more. A cursor
  // that does not move ends it, and so does a log longer than AUDIT_MAX_PAGES pages. A page
  // that cannot be read stops it too, and what was read stays: `next` is the cursor to retry
  // from, and `resume` (entries and cursor) carries on from there.
  async function collectAudit(readPage, onPage, resume) {
    var entries = resume ? resume.entries.slice() : [];
    var before = resume ? resume.before : null;
    var pages = 0, complete = false, failed = false;
    while (pages < AUDIT_MAX_PAGES) {
      var r;
      try { r = await readPage(before); } catch (e) { failed = true; break; }
      pages++;
      entries = entries.concat(r.entries || []);
      if (onPage) onPage(entries.length);
      if (!r.next || r.next === before) { complete = true; break; }
      before = r.next;
    }
    return { entries: entries, complete: complete, failed: failed, next: before };
  }

  // ---- Security page ----
  function tokenRow(a, note, heading) {
    var name = String(a.name || a.id);
    var btn = el("button", { class: "ghost", type: "button", "data-key": a.id,
                             text: a.revoked ? "Revoked" : "Revoke",
                             "aria-label": a.revoked ? name + " is revoked" : "Revoke " + name,
                             disabled: a.revoked || DEMO ? "disabled" : null,
                             title: DEMO ? RECORDED_LABEL : null });
    var armed = false, armedAt = 0, sending = false;
    function disarm() {
      armed = false;
      btn.textContent = "Revoke";
      btn.setAttribute("aria-label", "Revoke " + name);
    }
    btn.onblur = function () { if (armed) disarm(); };
    btn.onclick = async function () {
      if (btn.disabled || sending) return;
      if (!armed) {
        armed = true;
        armedAt = Date.now();
        btn.textContent = "Confirm revoke";
        btn.setAttribute("aria-label", "Confirm revoking " + name);
        return;
      }
      // A double-click is two quick clicks on one button: the second is not a confirmation.
      if (Date.now() - armedAt < CONFIRM_AFTER_MS) return;
      armed = false;
      sending = true;
      btn.disabled = true;
      try {
        await adminApi("/agents/" + encodeURIComponent(a.id) + "/revoke", { method: "POST" });
        btn.textContent = "Revoked";
        btn.setAttribute("aria-label", name + " is revoked");
        note.textContent = name + " is revoked.";
        heading.focus();
      } catch (e) {
        btn.disabled = false;
        disarm();
        note.textContent = "Couldn't revoke " + name + ". Try again.";
        btn.focus();
      }
      sending = false;
    };
    return el("tr", {}, [
      el("td", { text: name }),
      el("td", { text: TOKEN_CAN[a.scope] || "Nothing yet" }),
      el("td", { class: "n rv-hide-s", text: lastUsedText(a.last_used) }),
      el("td", { class: "n" }, [btn])
    ]);
  }
  function tokensCard(agents) {
    var note = el("p", { class: "rv-live", role: "status", "aria-live": "polite" });
    var heading = { tabindex: "-1", id: "rv-tokens-h" };
    var h = el("h2", heading, ["Tokens and what they can do"]);
    var body;
    if (agents === null) {
      body = el("p", { class: "rv-empty", text: "The list of tokens could not be read." });
    } else if (!agents.length) {
      body = el("div", { class: "rv-empty" }, [
        el("p", { text: "No token has been issued, so nothing can read this host." }),
        el("button", { class: "link", type: "button", text: "Open the Agents page",
                       onclick: function () { go("agents"); } })
      ]);
    } else {
      body = el("div", { class: "rv-scroll" }, [el("table", { class: "rv-table" }, [
        el("thead", {}, [el("tr", {}, [el("th", { text: "Token" }), el("th", { text: "Can do" }),
          el("th", { class: "n rv-hide-s", text: "Last used" }), el("th", {})])]),
        el("tbody", {}, agents.map(function (a) { return tokenRow(a, note, h); }))])]);
    }
    var card = rvCard("Tokens and what they can do", "Tokens", [body, note]);
    card.querySelector(".rv-ch h2").replaceWith(h);
    if (DEMO) card.appendChild(el("p", { class: "rv-note", text: RECORDED_LABEL }));
    return card;
  }
  // Erasing one person's reports is an administrator's job, done with the API, and the console
  // has no control for it. The panel only says so, and only on a host that holds more than one
  // user id, since with one identity there is no one person to erase.
  function eraseCard(p) {
    if (!canErase(p)) return null;
    return el("div", { class: "rv-block" }, [
      el("h3", { text: "Erase one user's reports" }),
      el("p", { class: "rv-note", text: "An admin does this with the API, not from the console, " +
        "so that evidence is never erased here by a slip. Each request is recorded in the audit log " +
        "and cannot be undone." }),
      el("p", { class: "rv-note", text: "Read the Maintenance section of docs/api-reference.md in the StepStitch repository " +
        "first. Check that your host stores a real user id with each report: a host that stores " +
        "every report under one shared identity would erase all of them." })
    ]);
  }
  // With exactly one identity there is no one person to erase. With none (an empty host) or
  // with no count at all, the host has nothing to say about it.
  function singleIdentityNote(p) {
    return p.distinct_users === 1
      ? el("p", { class: "rv-note", text: "This host holds reports from one identity, so there is " +
          "no one person to erase." }) : null;
  }
  // A long log goes to a file; the page shows its first lines only, so one huge text node
  // never stalls the page.
  var AUDIT_SHOWN_LINES = 400;
  function saveJson(text, name) {
    var url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
    var a = el("a", { href: url });
    a.download = name;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 0);
  }
  function auditCard() {
    var out = el("div", { class: "rv-audit" });
    var status = el("p", { class: "rv-live", role: "status", "aria-live": "polite" });
    var btn = el("button", { class: "ghost", type: "button", text: "Download the audit log" });
    function readPage(before) {
      return api("/audit?limit=" + AUDIT_PAGE +
                 (before ? "&before=" + encodeURIComponent(before) : ""));
    }
    async function read(resume) {
      btn.disabled = true;
      clear(out);
      status.textContent = resume ? "Reading on from where it stopped…" : "Reading the log…";
      var all = await collectAudit(readPage, function (n) {
        status.textContent = "Read " + n.toLocaleString() + " entries…";
      }, resume);
      var n = all.entries.length;
      var retry = null;
      if (all.failed && !n) {
        status.textContent = "Couldn't read the audit log. Try again.";
      } else {
        var json = JSON.stringify(all.entries, null, 2);
        var lines = json.split("\n");
        var count = n.toLocaleString() + (n === 1 ? " entry" : " entries");
        status.textContent = all.failed
          ? "A page could not be read, so this is partial: " + count + ", newest first. " +
            "Nothing older than these was read."
          : count + ", newest first." + (all.complete ? ""
              : " The log is longer than this reads, so these are the newest.");
        var wrap = el("div", { class: "rv-json-wrap" }, [
          copyBtn(function () { return json; }, "Copy the JSON"),
          el("button", { class: "ghost", type: "button", text: "Save as a file",
                         onclick: function () { saveJson(json, "stepstitch-audit-log.json"); } }),
          el("pre", { class: "rv-json", tabindex: "0", "aria-label": "Audit log as JSON" },
             [el("code", { text: lines.slice(0, AUDIT_SHOWN_LINES).join("\n") })])
        ]);
        if (lines.length > AUDIT_SHOWN_LINES) {
          wrap.appendChild(el("p", { class: "rv-note", text: "Showing the first " +
            AUDIT_SHOWN_LINES + " of " + lines.length.toLocaleString() + " lines. Copy it or " +
            "save the file to get all of it." }));
        }
        out.appendChild(wrap);
        if (all.failed) {
          retry = el("button", { class: "ghost", type: "button",
                                 text: "Read on from where it stopped",
                                 onclick: function () { return read({ entries: all.entries,
                                                                     before: all.next }); } });
          out.appendChild(el("div", { class: "row-actions" }, [retry]));
        }
      }
      btn.disabled = false;
      (retry || btn).focus();
    }
    btn.onclick = function () { return read(null); };
    return el("div", { class: "rv-block" }, [
      el("h3", { text: "Audit log" }),
      el("p", { class: "rv-note", text: securityCopy().note }),
      el("div", { class: "row-actions" }, [btn]), status, out
    ]);
  }
  async function renderSecurity() {
    var p, agents = null;
    try {
      p = await adminApi("/posture");
      agents = (await adminApi("/agents").catch(function () { return null; }) || {}).agents || null;
    } catch (e) { return fail(e); }
    var tiles = securityTiles(p);
    var erase = eraseCard(p);
    var schedule = isCount(p.purge_interval_hours)
      ? el("p", { class: "rv-note", text: "Expired reports are purged on a schedule. " +
          "There is no purge button here." }) : null;
    return rolePage("What StepStitch holds, and who can reach it",
      securityCopy().sub,
      [tiles.length ? tileList(tiles) : null,
       el("div", { class: "rv-cols" }, [
         tokensCard(agents),
         rvCard("Data requests", "Audited", [el("div", { class: "rv-blocks" },
           [erase, singleIdentityNote(p), auditCard(), schedule])])
       ])]);
  }
  // ---- end of Security ----

  // ---- Leadership ----
  // Are customer bugs getting fixed, and can we prove it? Every figure counts reports and
  // fixes proven by a passing proof. A claim that nobody proved is a note, never a bar.
  var WEEK_CHOICES = [4, 8, 12, 26];
  function weeksChoice() {
    // The sample holds a few days, so four weeks is the span that fills its chart.
    var dflt = DEMO ? 4 : 8;
    var w = parseInt(prefText("weeks", String(dflt)), 10);
    return WEEK_CHOICES.indexOf(w) < 0 ? dflt : w;
  }
  function dateText(iso, withYear) {
    var t = parseWhen(iso);
    if (t === null) return "";
    var o = { day: "numeric", month: "short", timeZone: "UTC" };
    if (withYear) o.year = "numeric";
    return new Date(t).toLocaleDateString(undefined, o);
  }
  // Where the figures start: the effective start of the window, which is the first week or
  // the oldest report still held, whichever is later.
  function dataSince(lead) {
    var text = dateText(lead.window_start || lead.covered_since, true);
    return text ? "data since " + text : null;
  }
  function leadershipTiles(lead, headline) {
    var tiles = [];
    var h = headline || {};
    var counted = (lead.weeks || []).filter(function (w) { return isCount(w.proven); });
    if (counted.length) {
      var total = counted.reduce(function (sum, w) { return sum + w.proven; }, 0);
      tiles.push({ key: "proven", value: String(total),
                   label: total === 1 ? "fix proven" : "fixes proven",
                   note: isCount(h.claimed_unproven) && h.claimed_unproven > 0
                     ? claimedNote(h.claimed_unproven) : null });
    }
    if (isCount(lead.median_report_to_proven_hours)) {
      var notes = ["from the first stored report"];
      if (isCount(lead.previous_median_report_to_proven_hours)) {
        notes.push("was " + hoursText(lead.previous_median_report_to_proven_hours) + " the " +
                   (lead.weeks || []).length + " weeks before");
      }
      tiles.push({ key: "median", value: hoursText(lead.median_report_to_proven_hours),
                   label: "median report to proven fix", note: notes });
    }
    if (isCount(lead.reports_fixed)) {
      tiles.push({ key: "fixed", value: lead.reports_fixed.toLocaleString(),
                   label: lead.reports_fixed === 1 ? "report whose bug was fixed"
                                                   : "reports whose bug was fixed", note: null });
    }
    if (isCount(lead.came_back)) {
      tiles.push({ key: "back", value: String(lead.came_back),
                   label: "reported again after a proven fix", note: null });
    }
    return tiles;
  }
  // One bar per week. A week the host held no reports for has no value (null), which is not
  // the same as a week with no fix (0): the first is drawn dashed, the second empty.
  function weekRows(lead) {
    var weeks = lead.weeks || [];
    var top = Math.max(1, Math.max.apply(null, weeks.map(function (w) {
      return isCount(w.proven) ? w.proven : 0;
    })));
    return weeks.map(function (w) {
      var has = isCount(w.proven);
      return { label: "Week of " + dateText(w.start, false), value: has ? w.proven : null,
               nodata: !has, pct: has ? Math.round(w.proven / top * 100) : 0 };
    });
  }

  // ---- Leadership page ----
  function weeksSelector(now) {
    return el("div", { class: "afilter", role: "group", "aria-label": "Weeks to cover" },
      WEEK_CHOICES.map(function (n) {
        return el("button", { class: "afchip", type: "button", "data-key": String(n),
                              "aria-pressed": String(n === now), text: n + " weeks",
                              onclick: function () {
                                if (n === now) return;
                                setPref("weeks", String(n));
                                pendingFocus = { sel: ".afchip", key: String(n) };
                                go("needs");
                              } });
      }));
  }
  function weeksCard(lead) {
    var rows = weekRows(lead).map(function (r) {
      return el("li", { class: "rv-week" }, [
        el("span", { class: "rv-wl", text: r.label }),
        el("div", { class: "rv-track" + (r.nodata ? " nodata" : ""), "aria-hidden": "true" },
           [r.nodata ? null : el("i", { style: "width:" + r.pct + "%" })]),
        el("span", { class: "rv-wv" + (r.nodata ? " muted" : ""),
                     text: r.nodata ? "No data" : String(r.value) })
      ]);
    });
    return rvCard("Fixes proven per week", "Proven fixes only", [
      el("ul", { class: "rv-weeks" }, rows),
      el("p", { class: "rv-note rv-pad", text: "Green is fixes proven by a passing proof. " +
        "A dashed bar is a week the host held no reports for, which is not the same as zero." })
    ]);
  }
  function byAppCard(lead) {
    var apps = lead.by_app || [];
    var body = apps.length
      ? el("div", { class: "rv-scroll" }, [el("table", { class: "rv-table" }, [
          el("thead", {}, [el("tr", {}, [el("th", { text: "App" }),
            el("th", { class: "n", text: "Open" }), el("th", { class: "n", text: "Proven" })])]),
          el("tbody", {}, apps.map(function (a) {
            return el("tr", {}, [el("td", { text: appName(a) }),
              el("td", { class: "n", text: String(a.open) }),
              isCount(a.proven) ? el("td", { class: "n", text: String(a.proven) })
                                : el("td", { class: "n muted", text: "No data" })]);
          }))])])
      : el("p", { class: "rv-empty", text: "No report is tagged with an app yet." });
    return rvCard("By app", "Reports", [body]);
  }
  async function renderLeadership(overview) {
    var lead = overview.leadership;
    var now = weeksChoice();
    var body, sub = "For leadership.";
    if (!lead) {
      body = [el("div", { class: "ny-empty" }, [
        el("p", { text: "This host does not report these figures." })])];
    } else if (!lead.covered_since) {
      body = [el("div", { class: "ny-empty" }, [
        el("p", { text: "No report is stored yet, so there is nothing to measure." })])];
    } else {
      var tiles = leadershipTiles(lead, overview.headline);
      var since = dataSince(lead);
      sub += " Last " + now + " weeks" + (since ? ", " + since : "") + ".";
      body = [tiles.length ? tileList(tiles) : null,
              engineeringFilter(), weeksSelector(now),
              el("div", { class: "rv-cols" }, [weeksCard(lead), byAppCard(lead)])];
    }
    return rolePage("Are customer bugs getting fixed, and can we prove it?", sub, body);
  }
  // ---- end of Leadership ----

  // ---- shape detail ---------------------------------------------------------------------
  // Sections render IN PLACE. Nothing is ever injected above what the operator is reading.
  var GRADE_TONE = { A: "ok", B: "ok", C: "warn", D: "warn", E: "bad", F: "bad" };

  async function openShape(shapeId, opts) {
    var o = opts || {};
    if (!o.fromHash) setHash("#/shape/" + encodeURIComponent(shapeId));
    currentShapeId = shapeId;
    if (current !== "board") { current = "board"; renderNav(); syncChrome(); }
    var ticket = viewTicket("board");
    // A refresh after an action keeps the page up until the new state arrives.
    if (!o.refresh) mountLoading(skeleton("detail"), ticket);
    var shape, trace;
    try {
      shape = (await api("/shapes/" + encodeURIComponent(shapeId))).shape;
      trace = await loadTrace(shape.representative_trace_id, o.execution);
      if (!lastStatus) {
        lastStatus = await adminApi("/status").catch(function () { return null; });
      }
      if (guideReady) await guideReady;
      await loadBlockers();   // the plain sentences for anything this test still needs
    } catch (e) { return mount(fail(e), ticket); }
    // The person moved on while this loaded.
    if (currentShapeId !== shapeId || stale(ticket)) return;
    var keep = o.refresh ? viewEl.scrollTop : 0;
    mount(shapeDetail(shape, trace, o.tab), ticket);
    if (keep) viewEl.scrollTop = keep;
    if (o.then) followThrough(o.then, o.tab);
  }
  // Arriving from a Needs-you button: carry on with what it asked for, on this page, where
  // the result shows. "run" starts the test runs only when they are this page's primary;
  // otherwise focus lands on the tab, the field or the button that does it.
  function followThrough(then, tab) {
    var card = viewEl.querySelector(".next-card");
    var primary = card ? card.querySelector("button.primary") : null;
    if (then === "run" && pageNext && pageNext.id === "freeze" && primary && !busy) {
      primary.focus();
      return pageNext.run(primary);
    }
    if (tab && selectTab) return selectTab(tab);
    var target = (card && card.querySelector("input")) || primary ||
                 (card && card.querySelector("button"));
    if (target) target.focus();
  }

  // One parallel burst, not six serial round-trips. `execution`: one already read (a
  // Needs-you button reads it to pick the action), so it is not read twice. Given null (a
  // read that failed), it is read again here. A read that fails leaves `execution` null, and
  // nextAction then offers only Retry.
  async function loadTrace(id, execution) {
    var paths = ["/summary", "/replayability", "/privacy-posture", "/diagnostic-summary",
                 "/verifications"];
    var results = await Promise.all(paths.concat([null]).map(function (p) {
      // The execution read is admin-scoped and lives outside the service prefix.
      if (p === null && execution) return Promise.resolve(execution);
      return p === null
        ? adminApi("/session/" + id + "/execution").catch(function () { return null; })
        : api("/session/" + id + p).catch(function () { return {}; });
    }));
    return {
      id: id,
      summary: results[0].summary || {},
      replayability: results[1].replayability || {},
      privacy: results[2] || {},
      diagnostic: (results[3].diagnostic || {}),
      verifications: results[4].verifications || [],
      execution: results[5] || null
    };
  }

  // Plain-language labels for the execution axis. The vocabulary is pinned in
  // service/stepstitch_service/execution.py and by test_execution_state.py.
  var EXECUTION_LABELS = {
    draft: { label: VOCAB.draft, plain: "Generated, not runnable yet" },
    ready: { label: "Ready to run", plain: "Ready to run. Nothing has run it yet." },
    reproduced: { label: VOCAB.reproduced, plain: "The failure was measured" },
    confirmed_fixed: { label: VOCAB.confirmed_fixed, plain: "Measured red, then measured green" }
  };

  // Phase 4: the single dominant status. One state, one next action, one
  // explanation — rendered above the fold on every trace, in both registers.
  // The vocabulary is execution.py's, never a fifth invention of this file.
  function workflowStripe(exec) {
    var steps = ["draft", "ready", "reproduced", "confirmed_fixed"];
    var stripe = el("div", { class: "workflow-stripe", role: "group",
                             "aria-label": "Execution progress" });
    var state = exec && exec.execution_state;
    if (!state) {
      stripe.appendChild(el("span", { class: "muted",
        text: tech ? "execution_state unavailable in this view"
                   : "Execution progress is not available in this view." }));
      return stripe;
    }
    var reached = steps.indexOf(state);
    stripe.appendChild(el("div", { class: "workflow-steps" },
      steps.map(function (s, i) {
        var known = EXECUTION_LABELS[s] || { label: s };
        var cls = "workflow-step" +
          (i < reached ? " done" : (i === reached ? " current" : ""));
        return el("span", { class: cls, text: tech ? s : known.label });
      })));
    stripe.appendChild(el("div", { class: "muted", text: exec.meaning || "" }));
    if (exec.next_action) {
      stripe.appendChild(el("div", { class: "workflow-next" }, [
        el("strong", { text: tech ? "next_action " : "Next: " }),
        el("span", { text: exec.next_action })
      ]));
    }
    if ((exec.blockers || []).length) {
      stripe.appendChild(el("div", { class: "muted",
        text: (tech ? "blockers: " : "Waiting on: ") +
          exec.blockers.map(function (b) { return b.title || b.id; }).join(", ") }));
    }
    return stripe;
  }

  function executionBox(exec) {
    if (!exec || !exec.execution_state) return null;
    var known = EXECUTION_LABELS[exec.execution_state] ||
                { label: exec.execution_state, plain: "" };
    var rows = [
      el("div", { class: "row-actions" }, [
        el("span", { class: "chip", text: tech ? exec.execution_state : known.label }),
        el("span", { class: "muted", text: exec.meaning || "" })
      ]),
      // The honest pair: did anyone actually RUN this, and who measured it.
      kvTable({
        "Red run happened": exec.red_ran ? "yes" : "no",
        "Green run happened": exec.green_ran ? "yes" : "no",
        "Evidence grade": exec.evidence_grade || "none recorded",
        "Frozen reproduction": exec.frozen
          ? ("yes, red verdict " + (exec.frozen_red_verdict || "?")) : "no",
        "Privacy profile": exec.profile || "—",
        "Schema status": exec.schema_status || "not a strict-schema profile",
        "Customer data in reproduction": exec.customer_data_status || "not_verified"
      })
    ];
    if ((exec.blockers || []).length) {
      rows.push(el("div", { class: "note", text: "Before this can run" }));
      // Plain sentences; the raw item (its code and the setting it names) under Technical.
      rows.push(el("ul", { class: "muted", style: "margin:4px 0 0;padding-left:18px" },
        exec.blockers.map(function (b) {
          if (!tech) return el("li", { text: explainBlocker(b).sentence });
          return el("li", {}, [
            el("strong", { text: b.title || b.id }),
            el("span", { text: ": " + (b.detail || "") + " (" + b.id + ")" })
          ]);
        })));
    }
    return box("Execution", rows);
  }

  function shapeDetail(shape, trace, initialTab) {
    var fp = shape.fingerprint || {};
    var rep = trace.replayability || {};
    var grade = rep.grade || "—";
    var root = el("div", { class: "detail", "data-failure-page": "1" });

    // Location and the way back live in the topbar breadcrumb, not inline above the content.
    renderCrumbs([
      { text: "Failures", onclick: renderBoard },
      { text: headlineFor(shape) }
    ]);

    // Verdict: the decision, above the fold — in whichever register the operator reads in.
    var facts = [];
    facts.push(shape.occurrences === 1 ? "1 person affected"
                                       : shape.occurrences + " people affected");
    if (tech) {
      if (rep.score !== undefined) facts.push("score " + rep.score);
      if (fp.failing_status) facts.push("HTTP " + fp.failing_status);
      if (fp.diagnostic_endpoint) facts.push(fp.diagnostic_endpoint);
    }
    var seen = relativeDay(shape.last_seen);
    if (seen) facts.push("last seen " + seen);

    var stageMeta = STAGES.filter(function (s) { return s.id === shape.stage; })[0] || STAGES[0];
    // The status line in plain words, from the same referee data as the strip below.
    var frozenNow = refereeOf(trace), fixNow = verifiedFix(trace);
    var stageNow = lifecycleStage(trace, frozenNow, fixNow);
    var blocked = stageNow === "written" &&
      (trace.execution || {}).execution_state === "draft" &&
      ((trace.execution || {}).blockers || []).length;
    var status = stageNow === "fixed" ? ["ok", VOCAB.confirmed_fixed]
               : stageNow === "failing" ? ["bad", VOCAB.reproduced]
               : blocked ? ["warn", VOCAB.needs_setup]
               : ["", VOCAB.draft + ", not run yet"];
    if (fixNow && fixNow.fixed_commit) facts.push("fixed in commit " + shortSha(fixNow.fixed_commit));
    root.appendChild(el("div", { class: "verdict" }, [
      glyph(fp, 58),
      el("div", {}, [
        el("h1", { class: tech ? "mono" : "", text: headlineFor(shape) }),
        // The guide docks here, so its button is the first focus stop after the title.
        el("div", { class: "guide-slot" }),
        el("div", { class: "facts" }, [
          tech
            ? el("span", { class: "pill " + (shape.stage === "fixed" ? "ok" : "acc"),
                           text: stageMeta.label })
            : el("span", { class: "pill " + status[0], text: status[1] })
        ].concat(facts.map(function (f) { return el("span", { text: f }); })))
      ]),
      el("div", { class: "grade" }, [
        tech
          ? el("span", { class: "pill " + (GRADE_TONE[grade] || ""), text: "grade " + grade })
          : el("span", { class: "pill " + (GRADE_TONE[grade] || ""),
                         text: confidenceBand(rep.score) })
      ])
    ]));

    // Status, the lifecycle strip and the one next action: the page and the guide agree.
    root.appendChild(failureTop(shape, trace));

    if (shape.prior_fixes && shape.prior_fixes.length) {
      var pf = shape.prior_fixes[0];
      root.appendChild(el("div", { class: "hint" }, [
        el("div", { class: "lab", text: "You have fixed this before" }),
        el("div", {}, [
          el("span", { text: tech
            ? (pf.fix_ref || pf.trace_id) + ": " +
              Math.round((pf.similarity || 0) * 100) + "% structural match (" +
              (pf.reasons || []).join(", ") + "). "
            : "Something that broke this same way was fixed in " +
              (pf.fix_ref || pf.trace_id) + ". Start there. " }),
          extLink(pf.run_url, "See the CI run")
        ])
      ]));
    } else if (tech && trace.diagnostic.recommended_next_step) {
      root.appendChild(el("div", { class: "hint" }, [
        el("div", { class: "lab", text: "Recommended next step" }),
        el("div", { text: trace.diagnostic.recommended_next_step })
      ]));
    }
    var recommended = !(shape.prior_fixes && shape.prior_fixes.length)
      ? trace.diagnostic.recommended_next_step : null;

    // What this stage means, and what an AI sees. Technical shows them expanded, as
    // before; the plain view keeps the long paragraphs one click away behind "Why?"
    // disclosures, so they are reachable without crowding the next action.
    var PACKET_NOTE =
      "The agent packet is exactly what an AI assistant receives: structure, scores, the " +
      "generated test, and, once a reproduction has run, the deep diagnostics from that " +
      "local run (failure stack, console errors, failed requests). Those come from " +
      "StepStitch's own run on this machine, never from the person who reported the bug, " +
      "and every string is scrubbed. The run targets the application YOU configured, " +
      "so what that app prints is only as customer-free as its data. From the report " +
      "itself: no page text, no values, no raw URLs.";
    if (tech) {
      var stageNote = teach("stage_" + shape.stage, stageMeta.teach);
      if (stageNote) root.appendChild(el("div", { style: "margin-top:14px" }, [stageNote]));
      var packetNote = teach("agent_packet", PACKET_NOTE);
      if (packetNote) root.appendChild(packetNote);
    } else {
      root.appendChild(el("div", { class: "whys" }, [
        whyDisclosure("Why this status?", stageMeta.teach),
        recommended ? whyDisclosure("What should a developer check first?", recommended) : null,
        whyDisclosure("How do we know what an AI sees?", PACKET_NOTE)
      ]));
    }

    // Sections
    // Tab wording follows the toggle too — "Repro" means nothing outside engineering.
    var TABS = [
      { id: "evidence", label: "Evidence", plain: "What happened",
        render: function () { return panelEvidence(shape, trace); } },
      { id: "repro", label: "Repro", plain: "The test",
        render: function () { return panelRepro(trace); } },
      { id: "verify", label: "Verify", plain: "Proof it's fixed",
        render: function () { return panelVerify(shape, trace); } },
      { id: "drafts", label: "Drafts", plain: "Ticket drafts",
        render: function () { return panelDrafts(trace); } },
      { id: "agent", label: "Agent view", plain: "What an AI sees",
        render: function () { return panelAgent(trace); } },
      { id: "attest", label: "Attestation", plain: "Signed record",
        render: function () { return panelAttest(trace); } }
    ];
    var tabs = el("div", { class: "tabs", role: "tablist", "aria-label": "Evidence sections" });
    var panel = el("div", { class: "panel", id: "tabpanel", role: "tabpanel",
                            "aria-live": "polite" });
    var active = initialTab || "evidence";
    function select(id) {
      active = id;
      Array.prototype.forEach.call(tabs.children, function (btn) {
        btn.setAttribute("aria-selected", btn.dataset.tab === id ? "true" : "false");
        btn.setAttribute("tabindex", btn.dataset.tab === id ? "0" : "-1");
      });
      clear(panel);
      var out = TABS.filter(function (t) { return t.id === id; })[0].render();
      if (out instanceof Promise) {
        panel.appendChild(spinner());
        out.then(function (node) { clear(panel); panel.appendChild(node); })
           .catch(function (e) { clear(panel); panel.appendChild(fail(e)); });
      } else {
        panel.appendChild(out);
      }
    }
    TABS.forEach(function (t) {
      var b = el("button", { text: tech ? t.label : t.plain, role: "tab",
                             "aria-controls": "tabpanel",
                             onclick: function () { select(t.id); } });
      b.dataset.tab = t.id;
      tabs.appendChild(b);
    });
    root.appendChild(tabs);
    root.appendChild(panel);
    select(active);
    selectTab = function (id) {
      select(id);
      var btn = tabs.querySelector('[data-tab="' + id + '"]');
      if (btn) { btn.focus(); btn.scrollIntoView({ block: "nearest" }); }
    };
    return root;
  }

  function panelEvidence(shape, trace) {
    var rep = trace.replayability || {};
    var wrap = el("div", {});

    // Replayability warnings, grouped. Six identical "templated route" warnings is one line,
    // not a thirty-line JSON array.
    var byCode = {};
    (rep.warnings || []).forEach(function (w) {
      (byCode[w.code] = byCode[w.code] || []).push(w);
    });
    var warnRows = Object.keys(byCode).map(function (code) {
      var group = byCode[code];
      var steps = group.map(function (w) { return w.step_index; })
                       .filter(function (s) { return s !== undefined && s !== null; });
      var body = tech
        ? (group[0].detail || "") + (steps.length ? "  (steps " + steps.join(", ") + ")" : "")
        : (WARNINGS[code] || group[0].detail || code.replace(/_/g, " "));
      return el("div", { style: "margin-bottom:8px" }, [
        el("div", {}, [
          el("span", { class: "pill warn",
                       text: group.length + (tech ? "×" : (group.length === 1 ? " step" : " steps")) }),
          tech ? el("span", { text: " " + code.replace(/_/g, " ") }) : null
        ]),
        el("div", { class: "note", text: body })
      ]);
    });

    var signals = rep.signals || {};
    wrap.appendChild(el("div", { class: "grid2" }, [
      box(tech ? "Replayability" : VOCAB.replayability, [
        tech
          ? el("div", {}, [
              el("span", { class: "pill " + (GRADE_TONE[rep.grade] || ""),
                           text: "grade " + (rep.grade || "—") }),
              el("span", { class: "muted",
                           text: "  score " + (rep.score !== undefined ? rep.score : "—") })
            ])
          : el("div", {}, [
              el("span", { class: "pill " + (GRADE_TONE[rep.grade] || ""),
                           text: confidenceBand(rep.score) })
            ]),
        el("div", { class: "note", text: tech
          ? [signals.steps + " steps", signals.interactive + " interactive",
             signals.stable_selectors + " stable selectors"].join(" · ")
          : signals.steps + " steps were recorded, " + signals.interactive +
            " of them things the person clicked or typed into." }),
        warnRows.length
          ? el("div", { style: "margin-top:12px" }, [
              el("div", { class: "note", style: "margin-top:0",
                          text: tech ? "" : "What could make the test unreliable:" })
            ].concat(warnRows))
          : null
      ]),
      privacyProof(trace)
    ]));

    // How far execution actually got, and the evidence for it. Separate from the
    // verdict on purpose: "a verdict was recorded" and "StepStitch ran it" are
    // different claims, and the console must never let one read as the other.
    var execBox = executionBox(trace.execution);
    if (execBox) wrap.appendChild(execBox);

    wrap.appendChild(box(tech ? "Fingerprint: how this failure is identified"
                              : "How we know these reports are the same bug", [
      el("div", { style: "display:flex;gap:14px;align-items:center" }, [
        glyph(shape.fingerprint, 44),
        el("div", { class: "note", text: tech
          ? "Templated routes and structural selectors only. Nothing here can identify a " +
            "person, which is why the failure and its fix stay matchable after retention " +
            "purges the trace body."
          : "We match on the structure of the failure (which page, which control, what went " +
            "wrong), never on anything about the person who hit it. That is also why this " +
            "keeps working after the report itself is deleted." })
      ]),
      tech ? kvTable(shape.fingerprint) : null
    ]));

    if (shape.trace_ids && shape.trace_ids.length > 1) {
      wrap.appendChild(box(tech ? shape.occurrences + " traces share this failure"
                                : shape.occurrences + " people reported this", [
        el("ul", { class: "tight mono" }, shape.trace_ids.map(function (t) {
          return el("li", { text: t });
        }))
      ]));
    }
    return wrap;
  }

  // Privacy proof — plain-language narrative, backed by the same scrubbed_fields data the
  // server reports. Never a raw JSON dump: this is the panel a compliance reviewer reads.
  function privacyProof(trace) {
    var scrub = (trace.privacy || {}).scrub || {};
    var fields = scrub.scrubbed_fields || [];
    var never = (trace.privacy || {}).never_captured || [];
    var narrative = fields.length
      ? "Before this report was stored, StepStitch stripped " + fields.length + " field" +
        (fields.length === 1 ? "" : "s") + " that could have carried sensitive information. " +
        "The original values were never written to disk."
      : "Nothing in this report needed scrubbing. No SSNs, account numbers, emails or other " +
        "sensitive patterns were found in the text StepStitch kept.";
    return box("Privacy proof", [
      el("div", { text: narrative }),
      fields.length ? el("div", { class: "note", text: "What was scrubbed:" }) : null,
      fields.length ? el("ul", { class: "tight mono" }, fields.map(function (f) {
        return el("li", { text: f });
      })) : null,
      never.length ? el("div", { class: "note", text: "Regardless of this trace, StepStitch never captures, ever:" }) : null,
      never.length ? el("div", { class: "chips" }, never.map(function (n) {
        return el("span", { class: "chip strike", text: n });
      })) : null,
      el("div", { class: "note", text: "Checked by the server-side scrubber on every ingest, " +
        "independent of the SDK." })
    ]);
  }

  // The four honest answers, in the words an operator uses. StepStitch derives these from
  // what it observed; the console only renders them.
  var REPRO_VERDICTS = {
    reproduced: { label: VOCAB.reproduced, tone: "bad",
      plain: "The failure happened again here." },
    not_reproduced: { label: "Could not reproduce", tone: "ok",
      plain: "The app behaved correctly. This evidence does not fail here." },
    needs_setup: { label: VOCAB.needs_setup, tone: "warn",
      plain: "Something required is missing, so the test was not run." },
    inconclusive: { label: "Inconclusive", tone: "warn",
      plain: "No reliable answer. See the detail below." }
  };

  function reproVerdict(res, known) {
    if (res && res.status === "refused") {
      return el("div", {}, [
        el("span", { class: "pill warn", text: "Refused" }),
        el("p", { class: "muted", text: res.detail || "" })
      ]);
    }
    var meta = REPRO_VERDICTS[res.verdict] || { label: res.verdict, tone: "warn", plain: "" };
    var kids = [
      el("div", { class: "row-actions" }, [
        el("span", { class: "pill " + meta.tone, text: meta.label }),
        res.flaky ? el("span", { class: "pill warn", text: "flaky" }) : null
      ].filter(Boolean)),
      el("p", {}, [document.createTextNode(meta.plain)]),
      el("p", { class: "muted", text: res.detail || "" })
    ];
    (res.blockers || []).forEach(function (b) {
      kids.push(el("p", { class: "muted", text: tech ? "· " + b.title + ": " + b.detail
                                                    : explainBlocker((known || []).filter(
                                                        function (k) { return k.id === b.id; }
                                                      )[0] || b).sentence }));
    });
    if (res.script_sha256) {
      kids.push(el("p", { class: "note",
        text: "Frozen test sha256 " + String(res.script_sha256).slice(0, 16) +
              "… Verification reruns exactly these bytes." }));
    }
    return el("div", {}, kids);
  }

  async function panelRepro(trace) {
    var wrap = el("div", {});
    var full = await api("/session/" + trace.id + "/playwright").catch(function () { return {}; });
    var code = full.playwright_code || "";
    // In local mode StepStitch DOES run this, so the note must not claim otherwise.
    var isLocal = !!(lastStatus && lastStatus.local_mode);
    var actions = [copyBtn(function () { return code; }, "Copy test")];
    var runOut = el("div", { style: "margin-top:12px" });
    if (isLocal) {
      var runBtn = el("button", { class: "primary", text: "Reproduce locally" });
      var cancelBtn = el("button", { class: "ghost", text: "Cancel", hidden: true });
      var inflight = null;
      runBtn.onclick = async function () {
        runBtn.disabled = true;
        runBtn.textContent = "Running…";
        cancelBtn.hidden = false;
        clear(runOut);
        runOut.appendChild(el("p", { class: "muted",
          text: "Running the frozen test against your app. This opens a headless browser " +
                "on this machine. Nothing is uploaded." }));
        var controller = new AbortController();
        inflight = controller;
        try {
          var res = await adminApi("/session/" + trace.id + "/reproduce", {
            method: "POST",
            body: JSON.stringify({ runs: 1, timeout_seconds: 120 }),
            headers: { "Content-Type": "application/json" },
            signal: controller.signal
          });
          clear(runOut);
          runOut.appendChild(reproVerdict(res, (trace.execution || {}).blockers));
        } catch (e) {
          clear(runOut);
          runOut.appendChild(controller.signal.aborted
            ? el("p", { class: "muted", text: "Cancelled. No verdict was reached." })
            : fail(e));
        }
        inflight = null;
        cancelBtn.hidden = true;
        runBtn.disabled = false;
        runBtn.textContent = "Reproduce locally";
      };
      cancelBtn.onclick = function () { if (inflight) inflight.abort(); };
      actions.push(runBtn, cancelBtn);
    }
    wrap.appendChild(box("Deterministic Playwright reproduction", [
      el("div", { class: "row-actions" }, actions),
      el("pre", { text: code }),
      runOut,
      el("div", { class: "note", text: isLocal
        ? "Running it here uses a headless browser on this machine, against the app you " +
          "configured. Your CI runs the identical test to prove a fix."
        : "Text only. StepStitch never runs this; your CI does." })
    ]));
    var min = await api("/session/" + trace.id + "/minimal-repro").catch(function () { return null; });
    if (min && min.playwright_code) {
      wrap.appendChild(box("Minimal repro", [
        el("div", { class: "muted", text: "Reduced from " + min.original_steps + " to " +
                                          min.reduced_steps + " steps (the failing path)." }),
        el("div", { class: "row-actions", style: "margin-top:10px" },
           [copyBtn(function () { return min.playwright_code; }, "Copy minimal test")]),
        el("pre", { text: min.playwright_code })
      ]));
    }
    var frag = await api("/session/" + trace.id + "/fragility").catch(function () { return null; });
    if (frag && (frag.fragility || []).length) {
      var rows = frag.fragility.map(function (f) {
        var pct = Math.round((f.risk || 0) * 100);
        var tone = pct >= 70 ? "bad" : (pct >= 40 ? "warn" : "ok");
        return el("tr", {}, [
          el("td", { class: "k", text: "step " + f.step_index }),
          el("td", {}, [el("span", { class: "pill " + tone, text: pct + "%" })]),
          el("td", { text: f.stability }),
          el("td", { class: "muted", text: f.recommendation })
        ]);
      });
      wrap.appendChild(box("Fragility: what is most likely to break", [
        el("table", {}, [el("tbody", {}, rows)])
      ]));
    }
    return wrap;
  }

  // A CI verdict in the reader's words. The Technical view shows the code itself.
  var VERDICT_WORDS = {
    confirmed_fixed: VOCAB.confirmed_fixed, not_fixed: "Still fails after the fix",
    reproduced_unfixed: VOCAB.reproduced + ", no fix yet",
    not_reproduced: "Passed before the fix", held_out_failed: VOCAB.held_out_failed,
    tests_modified: "The fix changed the tests", repro_mismatch: "CI ran a different test",
    unverified_template: "Old workflow, not refereed"
  };

  // Closing the loop: the console used to dead-end here. Fix Memory stays empty until CI
  // reports a pre/post result, so the snippet that does it is generated inline.
  async function panelVerify(shape, trace) {
    var wrap = el("div", {});
    // Verification is a property of the SHAPE, not of one trace: the header can read "Fixed"
    // because a sibling trace went red->green. Gather every member's runs so the panel agrees
    // with the column the card is sitting in.
    var perTrace = await Promise.all((shape.trace_ids || [trace.id]).map(function (tid) {
      return api("/session/" + tid + "/verifications")
        .then(function (r) { return (r.verifications || []); })
        .catch(function () { return []; });
    }));
    var list = [].concat.apply([], perTrace).sort(function (a, b) {
      return String(b.created_at || "").localeCompare(String(a.created_at || ""));
    });
    var origin = window.location.origin;
    // Least privilege: this snippet is handed to CI, and CI gets the narrow
    // verify-scoped token (fetch the repro, post the verdict, nothing else) — never the
    // operator's admin bearer. The Agents tab issues it; the gate copy promises exactly
    // this ("no agent ever receives this credential").
    var snippet =
      "# StepStitch: report the repro outcome so the fix is provable.\n" +
      "# Run the generated test BEFORE the fix (expect fail) and AFTER (expect pass).\n" +
      "# STEPSTITCH_VERIFY_TOKEN is a CI token (it can only report results), issued\n" +
      "# from the Agents tab or Setup. CI never needs the admin token.\n" +
      "curl -sS -X POST \\\n" +
      "  " + origin + API + "/session/" + trace.id + "/verify \\\n" +
      "  -H \"Authorization: Bearer $STEPSTITCH_VERIFY_TOKEN\" \\\n" +
      "  -H 'Content-Type: application/json' \\\n" +
      "  -d '{\"pre_passed\": false, \"post_passed\": true,\n" +
      "       \"fix_ref\": \"'\"$GIT_COMMIT\"'\", \"run_url\": \"'\"$CI_RUN_URL\"'\"}'\n" +
      "\n# Only pre=fail -> post=pass is a fix, and only a refereed report confirms it:" +
      "\n# a report like this one (no script_sha256 / changed_test_paths /" +
      "\n# template_version) lands as unverified_template. Use the generated" +
      "\n# stepstitch-repro workflow (template v3) to record confirmed_fixed.";

    if (list.length) {
      var rows = list.map(function (v) {
        // Referee verdicts (repro_mismatch / tests_modified / unverified_template) are
        // never a fix: warn, like an invalid repro — the run says nothing either way.
        var tone = v.verdict === "confirmed_fixed" ? "ok"
                 : (["not_reproduced", "repro_mismatch", "tests_modified",
                     "unverified_template"].indexOf(v.verdict) >= 0 ? "warn" : "bad");
        return el("tr", {}, [
          el("td", {}, [el("span", { class: "pill " + tone,
                                     text: tech ? v.verdict : (VERDICT_WORDS[v.verdict] || v.verdict) })]),
          el("td", { class: "k mono", text: v.trace_id || "—" }),
          el("td", { class: "k", text: v.fix_ref || "—" }),
          el("td", {}, [extLink(v.run_url, "CI run") || el("span", { class: "muted", text: "—" })]),
          el("td", { class: "muted", text: String(v.created_at || "").slice(0, 19) })
        ]);
      });
      wrap.appendChild(box("Verification history for this failure", [
        el("table", {}, [
          el("thead", {}, [el("tr", {}, [tech ? "Verdict" : "Result", "Trace", "Fix", "Run", "When"]
            .map(function (h) { return el("th", { text: h }); }))]),
          el("tbody", {}, rows)
        ]),
        el("div", { class: "note", text: tech
          ? "confirmed_fixed derives only from pre_passed=false plus post_passed=true, " +
            "reported by a CI run that ran the hash-pinned reproduction and changed no tests. " +
            "StepStitch never runs code and never merges."
          : "A fix counts only when the test failed before it and passed after it, in a CI " +
            "run that ran the pinned test and changed no tests. StepStitch never runs your " +
            "code and never merges." })
      ]));
    } else {
      wrap.appendChild(box("No CI result reported yet", [
        el("div", { class: "muted", text: "This failure stays untriaged, and the verified-fix " +
          "corpus stays empty, until your CI reports whether the test failed before the fix " +
          "and passed after it. Wire this once:" })
      ]));
    }
    wrap.appendChild(box("Report from CI", [
      el("div", { class: "row-actions" }, [copyBtn(function () { return snippet; }, "Copy snippet")]),
      el("pre", { text: snippet })
    ]));
    return wrap;
  }

  var CONNECTORS = { servicenow: "ServiceNow", salesforce: "Salesforce", genesys: "Genesys",
                     jira: "Jira", zendesk: "Zendesk", github_issues: "GitHub Issues",
                     linear: "Linear", slack: "Slack" };

  async function panelDrafts(trace) {
    var wrap = el("div", {});
    var r = await api("/session/" + trace.id + "/export-preview", { method: "POST" })
      .catch(function () { return { drafts: {} }; });
    var drafts = r.drafts || {};
    var names = Object.keys(drafts);
    wrap.appendChild(el("div", { class: "note", style: "margin-bottom:12px",
      text: "Previews only. Every field below is flat and sanitized, and nothing is sent " +
            "to the connector." }));
    if (!names.length) {
      wrap.appendChild(emptyState("No draft adapters are configured on this host."));
    } else {
      var grid = el("div", { class: "grid2" }, names.map(function (n) {
        return box(CONNECTORS[n] || n, [kvTable(drafts[n])]);
      }));
      wrap.appendChild(grid);
    }

    var prBtn = el("button", { class: "ghost", text: "Preview regression PR (dry run)" });
    var prOut = el("div", {});
    prBtn.onclick = async function () {
      clear(prOut); prOut.appendChild(spinner());
      try {
        var pr = await api("/session/" + trace.id + "/github/pr?dry_run=true",
          jsonPost({ approved_by: "console-preview", idempotency_key: "preview-pr-" + trace.id,
                     dry_run: true }));
        clear(prOut);
        prOut.appendChild(kvTable(pr.would_open || pr));
      } catch (e) {
        clear(prOut);
        prOut.appendChild(el("div", { class: "muted", text: e.message +
          ". The GitHub bridge is not configured on this host, which is expected." }));
      }
    };
    var delBtn = el("button", { class: "ghost", text: "Preview delivery (dry run)" });
    var delOut = el("div", {});
    delBtn.onclick = async function () {
      clear(delOut); delOut.appendChild(spinner());
      try {
        var d = await api("/session/" + trace.id + "/deliver?dry_run=true",
          jsonPost({ approved_by: "console-preview", idempotency_key: "preview-" + trace.id }));
        clear(delOut);
        delOut.appendChild(kvTable(d));
      } catch (e) {
        clear(delOut);
        delOut.appendChild(el("div", { class: "muted", text: e.message +
          ". Direct write may be disabled on this host, which is expected." }));
      }
    };
    wrap.appendChild(box("Dry runs", [
      el("div", { class: "row-actions" }, [prBtn, delBtn]), prOut, delOut,
      el("div", { class: "note", text: "A human reviews and merges. StepStitch never does." })
    ]));
    return wrap;
  }

  // The model's-eye view: the literal payload an agent receives. This is the one place raw JSON
  // is the right rendering — the bytes ARE the claim.
  // The five answers a fix can get. Wording matches the CLI and the API exactly, so an
  // operator reading the console and an agent reading the packet see the same verdicts.
  var FIX_VERDICTS = {
    fixed: { label: "Fixed", tone: "ok",
      plain: "Failed in every run before the change and passed in every run after, with the same frozen test. The hidden check agreed." },
    still_failing: { label: "Still failing", tone: "bad",
      plain: "The same failure, in the same way." },
    different_failure: { label: "Different failure", tone: "warn",
      plain: "It still fails, but not how it failed before. The change moved the problem." },
    held_out_failed: { label: VOCAB.held_out_failed, tone: "bad",
      plain: "The visible test passes, but a stricter hidden check of the same steps does not. The change satisfied the test without fixing the flow. Not a fix." },
    unable_to_verify: { label: "Unable to verify", tone: "warn",
      plain: "No reliable answer. Not a fix." }
  };

  function fixVerdict(res) {
    if (res && res.status === "refused") {
      return el("div", {}, [
        el("span", { class: "pill warn", text: "Refused" }),
        el("p", { class: "muted", text: res.detail || "" })
      ]);
    }
    var meta = FIX_VERDICTS[res.verdict] || { label: res.verdict, tone: "warn", plain: "" };
    var kids = [
      el("div", { class: "row-actions" }, [
        el("span", { class: "pill " + meta.tone, text: meta.label })
      ]),
      el("p", {}, [document.createTextNode(meta.plain)]),
      el("p", { class: "muted", text: res.detail || "" })
    ];
    if (res.script_sha256) {
      kids.push(el("p", { class: "note",
        text: "judged by frozen test " + String(res.script_sha256).slice(0, 16) + "…" }));
    }
    return el("div", {}, kids);
  }

  async function panelAgent(trace) {
    var tools = [
      ["get_trace_summary", "/summary"],
      ["get_replayability_score", "/replayability"],
      ["get_privacy_posture", "/privacy-posture"],
      ["get_diagnostic_summary", "/diagnostic-summary"],
      ["generate_playwright_repro", "/playwright"]
    ];
    var results = await Promise.all(tools.map(function (t) {
      return api("/session/" + trace.id + t[1]).catch(function (e) { return { error: e.message }; });
    }));
    var wrap = el("div", {});
    wrap.appendChild(el("div", { class: "note", style: "margin-bottom:12px",
      text: "This is the entire payload any connected LLM or agent can receive for this trace, " +
            "over the read-only MCP tools. Nothing outside this leaves your boundary." }));

    // Hand-off controls. The commands are shown rather than run: connecting an agent
    // touches the developer's own machine and their agent's config, which is not
    // something a web page should do behind their back.
    var handoff = el("div", { class: "row-actions", style: "margin-bottom:14px" }, [
      copyBtn(function () { return "stepstitch connect claude"; }, "Open in Claude Code"),
      copyBtn(function () { return "stepstitch connect codex"; }, "Open in Codex"),
      copyBtn(function () {
        return "stepstitch reproduce " + trace.id;
      }, "Copy agent command")
    ]);
    if (lastStatus && lastStatus.local_mode) {
      var verifyBtn = el("button", { class: "ghost", text: "Verify fix" });
      var verifyOut = el("div", { style: "margin-top:10px" });
      verifyBtn.onclick = async function () {
        verifyBtn.disabled = true;
        verifyBtn.textContent = "Verifying…";
        clear(verifyOut);
        verifyOut.appendChild(el("p", { class: "muted",
          text: "Rerunning the frozen reproduction. StepStitch decides. The agent does " +
                "not get a vote." }));
        try {
          var res = await adminApi("/session/" + trace.id + "/verify-fix", {
            method: "POST", body: JSON.stringify({ runs: 1, timeout_seconds: 120 }),
            headers: { "Content-Type": "application/json" }
          });
          clear(verifyOut);
          verifyOut.appendChild(fixVerdict(res));
        } catch (e) {
          clear(verifyOut);
          verifyOut.appendChild(fail(e));
        }
        verifyBtn.disabled = false;
        verifyBtn.textContent = "Verify fix";
      };
      handoff.appendChild(verifyBtn);
      wrap.appendChild(handoff);
      wrap.appendChild(verifyOut);
    } else {
      wrap.appendChild(handoff);
    }
    tools.forEach(function (t, i) {
      wrap.appendChild(box(null, [
        el("div", {}, [
          el("span", { class: "pill acc mono", text: t[0] }),
          el("span", { class: "muted mono", text: "  /session/{trace_id}" + t[1] })
        ]),
        el("pre", { style: "margin-top:10px", text: JSON.stringify(results[i], null, 2) })
      ]));
    });
    var never = (trace.privacy || {}).never_captured || [];
    if (never.length) {
      wrap.appendChild(box("Never reaches the model", [
        el("div", { class: "chips" }, never.map(function (n) {
          return el("span", { class: "chip strike", text: n });
        }))
      ]));
    }
    return wrap;
  }

  async function panelAttest(trace) {
    var r = await api("/session/" + trace.id + "/attestation");
    return el("div", {}, [
      box("Signed evidence attestation", [
        el("div", { text: "A canonical, tamper-evident evidence bundle" +
          (r.signed ? " signed with the tenant key." : " (unsigned, hash only).") +
          " Anyone can verify it independently; StepStitch holds no key." }),
        el("div", { style: "margin-top:10px" },
           [el("span", { class: "pill ok mono", text: r.bundle_sha256 || "" })]),
        el("pre", { style: "margin-top:10px", text: JSON.stringify(r.bundle, null, 2) }),
        r.signature ? el("div", { class: "note", text: "signature" }) : null,
        r.signature ? el("pre", { text: r.signature }) : null,
        el("div", { class: "note", text: r.verify_recipe || "" })
      ])
    ]);
  }

  // ---- agents ---------------------------------------------------------------------------
  var SCOPES = [
    ["none", "registered, no access"],
    ["summaries", "summaries · score · privacy posture"],
    ["repros", "+ the Playwright reproduction"],
    ["drafts", "+ sanitized ticket drafts"],
    ["verify", "CI token (can only report results)"]
  ];

  async function renderAgents(justIssued) {
    var ticket = viewTicket("agents");
    mount(spinner("Loading agents…"), ticket);
    var agents = [], activity = {};
    try {
      agents = (await adminApi("/agents")).agents || [];
      var audit = await api("/audit?limit=500").catch(function () { return { entries: [] }; });
      (audit.entries || []).forEach(function (e) {
        var d = e.detail || {};
        var id = d.agent_id || d.actor_id;
        if (!id) return;
        var a = activity[id] = activity[id] || { reads: 0, denials: 0, last: null };
        if (String(e.action).indexOf("denied") >= 0) a.denials++; else a.reads++;
        if (!a.last) a.last = e.created_at;
      });
    } catch (e) { return mount(fail(e), ticket); }
    if (stale(ticket)) return;   // the person moved on while this loaded

    var root = el("div", { class: "detail" }, [el("div", { class: "guide-slot" })]);
    var name = el("input", { placeholder: "agent name (e.g. Claude Desktop)",
                             "aria-label": "agent name" });
    var scope = el("select", { "aria-label": "scope" }, SCOPES.map(function (s) {
      return el("option", { value: s[0], text: s[0] + ": " + s[1] });
    }));
    scope.value = "summaries";
    var issued = el("div", {});

    var register = el("button", { class: "primary", text: "Issue token" });
    register.onclick = async function () {
      if (!name.value.trim()) return;
      try {
        var r = await adminApi("/agents", jsonPost({ name: name.value.trim(), scope: scope.value }));
        loadStatus();
        renderAgents(r);
      } catch (e) { clear(issued); issued.appendChild(fail(registerError(e))); }
    };

    root.appendChild(box("Connect an agent", [
      el("div", { class: "muted", text: "Each agent gets its own scoped, revocable token. " +
        "The scope is the ceiling on what it can read over MCP. The host refuses an " +
        "out-of-scope call rather than silently allowing it. Your admin credential is never shared." }),
      el("div", { class: "row-actions", style: "margin-top:12px" }, [name, scope, register]),
      issued
    ]));

    if (justIssued && justIssued.token) {
      var cfg = JSON.stringify({
        mcpServers: {
          stepstitch: {
            command: "python", args: ["-m", "stepstitch_service.mcp_cli"],
            env: { STEPSTITCH_BASE_URL: window.location.origin + API,
                   STEPSTITCH_TOKEN: justIssued.token }
          }
        }
      }, null, 2);
      root.appendChild(box("New token. Shown once, stored only as a hash", [
        el("pre", { text: justIssued.token }),
        el("div", { class: "row-actions" }, [copyBtn(function () { return justIssued.token; }, "Copy token")]),
        el("div", { class: "note", text: "MCP client config. Paste it into Claude, Copilot or any MCP client:" }),
        el("pre", { text: cfg }),
        el("div", { class: "row-actions" }, [copyBtn(function () { return cfg; }, "Copy config")])
      ]));
    }

    if (!agents.length) {
      root.appendChild(box("No agents connected", [
        el("div", { class: "muted", text: "Nothing can read this host over MCP until you issue " +
          "a scoped token above. That is the point: access is granted per agent, not per host." })
      ]));
    } else {
      var rows = agents.map(function (a) {
        var act = activity[a.id] || { reads: 0, denials: 0, last: null };
        var revoke = el("button", { class: "link", text: a.revoked ? "revoked" : "Revoke" });
        revoke.disabled = !!a.revoked;
        revoke.onclick = async function () {
          try { await adminApi("/agents/" + encodeURIComponent(a.id) + "/revoke", { method: "POST" }); }
          finally { renderAgents(); }
        };
        return el("tr", {}, [
          el("td", { text: a.name }),
          el("td", {}, [el("span", { class: "pill acc", text: a.scope })]),
          el("td", {}, [el("span", { class: "pill " + (a.revoked ? "bad" : "ok"),
                                     text: a.revoked ? "revoked" : "active" })]),
          el("td", { class: "mono", text: String(act.reads) }),
          el("td", { class: "mono", text: String(act.denials) }),
          el("td", { class: "muted", text: act.last ? String(act.last).slice(0, 19) : "—" }),
          el("td", {}, [revoke])
        ]);
      });
      root.appendChild(box("Connected agents", [
        el("table", {}, [
          el("thead", {}, [el("tr", {}, ["Name", "Scope", "Status", "Reads", "Denials", "Last seen", ""]
            .map(function (h) { return el("th", { text: h }); }))]),
          el("tbody", {}, rows)
        ])
      ]));
    }

    root.appendChild(box("What no agent can ever do", [
      el("div", { class: "chips" }, ["delete or purge traces", "change retention",
        "trigger the kill switch", "read raw traces or user identity", "write to a system of record",
        "open, approve, or merge a pull request"].map(function (t) {
          return el("span", { class: "chip strike", text: t });
        }))
    ]));
    mount(root, ticket);
  }

  // ---- governance -----------------------------------------------------------------------
  async function renderGovernance() {
    var ticket = viewTicket("governance");
    mount(spinner("Loading governance…"), ticket);
    var cfg, audit;
    try {
      cfg = await adminApi("/config/scrub");
      audit = await api("/audit?limit=200");
    } catch (e) { return mount(fail(e), ticket); }
    if (stale(ticket)) return;   // the person moved on while this loaded

    var root = el("div", { class: "detail" }, [el("div", { class: "guide-slot" })]);
    // Wire shape = the host's ScrubConfig document, verbatim: extra_redactions is a
    // list of [label, regex] PAIRS, keys/testids/templates are string lists, the save
    // is a PUT. server/tests/test_dashboard_contract.py pins these tokens against the
    // pydantic model — the first version of this page invented its own shape
    // ({overrides:{patterns:[{label,regex}]}}, POSTed) and silently saved nothing.
    var pending = {
      extra_redactions: (cfg.extra_redactions || []).slice(),
      extra_forbidden_keys: (cfg.extra_forbidden_keys || []).slice(),
      approved_testids: (cfg.approved_testids || []).slice(),
      route_templates: (cfg.route_templates || []).slice()
    };

    // Scrub policy
    var label = el("input", { placeholder: "label (e.g. empid)", "aria-label": "pattern label" });
    var regex = el("input", { placeholder: "regex (e.g. EMP-\\d+)", "aria-label": "pattern regex" });
    var keyIn = el("input", { placeholder: "metadata key", "aria-label": "metadata key" });
    var listNode = el("div", {});

    function drawLists() {
      clear(listNode);
      listNode.appendChild(el("div", { class: "note", text: "Custom redaction patterns" }));
      listNode.appendChild(pending.extra_redactions.length
        ? el("div", { class: "chips" }, pending.extra_redactions.map(function (p) {
            return el("span", { class: "chip mono", text: (p[0] || "?") + " · " + (p[1] || "") });
          }))
        : el("div", { class: "muted", text: "None yet." }));
      listNode.appendChild(el("div", { class: "note", text: "Extra dropped metadata keys" }));
      listNode.appendChild(pending.extra_forbidden_keys.length
        ? el("div", { class: "chips" }, pending.extra_forbidden_keys.map(function (k) {
            return el("span", { class: "chip mono", text: k });
          }))
        : el("div", { class: "muted", text: "None yet." }));
    }
    drawLists();

    var addPat = el("button", { class: "ghost", text: "Add pattern", onclick: function () {
      if (!label.value.trim() || !regex.value.trim()) return;
      pending.extra_redactions.push([label.value.trim(), regex.value.trim()]);
      label.value = ""; regex.value = ""; drawLists();
    } });
    var addKey = el("button", { class: "ghost", text: "Add key", onclick: function () {
      if (!keyIn.value.trim()) return;
      pending.extra_forbidden_keys.push(keyIn.value.trim()); keyIn.value = ""; drawLists();
    } });

    var previewIn = el("textarea", { rows: 3, style: "width:100%",
      "aria-label": "text to preview", placeholder: "Paste sample text to see what would be redacted…" });
    var previewOut = el("pre", { text: "" });
    var previewBtn = el("button", { class: "ghost", text: "Preview redaction",
      onclick: async function () {
        try {
          var r = await adminApi("/scrub/preview", jsonPost({ text: previewIn.value,
            extra_redactions: pending.extra_redactions }));
          previewOut.textContent = r.redacted || "";
        } catch (e) { previewOut.textContent = e.message; }
      } });
    var saveBtn = el("button", { class: "primary", text: "Save scrub policy",
      onclick: async function () {
        try { await adminApi("/config/scrub", jsonPut(pending)); renderGovernance(); }
        catch (e) { previewOut.textContent = e.message; }
      } });

    root.appendChild(box("Scrub policy", [
      el("div", { class: "muted", text: "Base profile " + (cfg.profile || cfg.base_profile || "—") +
        ". Additions can only tighten the boundary: they add redaction and can never remove a " +
        "built-in PII rule." }),
      el("div", { class: "row-actions", style: "margin-top:12px" }, [label, regex, addPat]),
      el("div", { class: "row-actions" }, [keyIn, addKey]),
      listNode,
      el("div", { style: "margin-top:14px" }, [previewIn]),
      el("div", { class: "row-actions" }, [previewBtn, saveBtn]),
      previewOut
    ]));

    // Strict allowlists — only meaningful when the base profile enforces the
    // strict schema (deny-by-default). The host says so explicitly; never inferred
    // from the profile name.
    if (cfg.strict_schema) {
      var testidIn = el("input", { placeholder: "data-testid (e.g. transfer-submit)",
        "aria-label": "approved testid" });
      var routeIn = el("input", { placeholder: "route template (e.g. /accounts/:id)",
        "aria-label": "route template" });
      var strictList = el("div", {});
      function drawStrict() {
        clear(strictList);
        strictList.appendChild(el("div", { class: "note", text: "Approved data-testid selectors" }));
        strictList.appendChild(pending.approved_testids.length
          ? el("div", { class: "chips" }, pending.approved_testids.map(function (t) {
              return el("span", { class: "chip mono", text: t });
            }))
          : el("div", { class: "muted",
              text: "None yet. Every semantic selector is rejected until you approve specific testids." }));
        strictList.appendChild(el("div", { class: "note", text: "Approved route templates" }));
        strictList.appendChild(pending.route_templates.length
          ? el("div", { class: "chips" }, pending.route_templates.map(function (t) {
              return el("span", { class: "chip mono", text: t });
            }))
          : el("div", { class: "muted",
              text: "None yet. Every route is rejected until you declare templates." }));
      }
      drawStrict();
      var addTestid = el("button", { class: "ghost", text: "Approve testid", onclick: function () {
        if (!testidIn.value.trim()) return;
        pending.approved_testids.push(testidIn.value.trim()); testidIn.value = ""; drawStrict();
      } });
      var addRoute = el("button", { class: "ghost", text: "Declare template", onclick: function () {
        if (!routeIn.value.trim()) return;
        pending.route_templates.push(routeIn.value.trim()); routeIn.value = ""; drawStrict();
      } });
      root.appendChild(box("Strict allowlists", [
        el("div", { class: "muted", text: "This profile is deny-by-default: only the static " +
          "data-testid values and route templates named here are accepted; everything else is " +
          "refused with a 422. The lists scope the checks; they can never disable them. " +
          "Saved together with the scrub policy above." }),
        el("div", { class: "row-actions", style: "margin-top:12px" }, [testidIn, addTestid]),
        el("div", { class: "row-actions" }, [routeIn, addRoute]),
        strictList
      ]));
    }

    // Audit
    var entries = audit.entries || [];
    if (!entries.length) {
      root.appendChild(box("Audit trail", [
        el("div", { class: "muted", text: "No entries yet. The trail fills as soon as anyone " +
          "reads evidence. Open a failure and come back." }),
        el("div", { class: "row-actions", style: "margin-top:10px" },
           [el("button", { class: "primary", text: "See the failures", onclick: function () { go("board"); } })])
      ]));
    } else {
      var arows = entries.map(function (e) {
        var d = e.detail || {};
        var ref = d.trace_id || d.correlation_id || d.shape_id || d.agent_id || "";
        return el("tr", {}, [
          el("td", { class: "k mono", text: String(e.created_at || "").slice(0, 19) }),
          el("td", {}, [el("span", { class: "pill", text: e.action })]),
          el("td", { text: e.actor }),
          el("td", { class: "muted mono", text: ref })
        ]);
      });
      root.appendChild(box("Audit trail: every operator read is recorded", [
        el("div", { class: "muted", text: "Newest first · " + entries.length +
          " entries · detail carries structural ids only, never PII." }),
        el("table", { style: "margin-top:10px" }, [
          el("thead", {}, [el("tr", {}, ["Time", "Action", "Actor", "Reference"].map(function (h) {
            return el("th", { text: h });
          }))]),
          el("tbody", {}, arows)
        ])
      ]));
    }
    mount(root, ticket);
  }

  // ---- URL state ------------------------------------------------------------------------
  // The console had no addressable state at all: a failure could not be linked to, and a
  // refresh dropped you back on Overview. Hash routing keeps that inside the page (no server
  // routes, nothing for the CSP to object to).
  // A view that writes its own hash has already rendered, but the hashchange that write
  // fires arrives later, after any synchronous guard has reset. Routing it would render
  // the view a second time, and an async render (Governance) remounts over whatever the
  // operator did in between: a pattern added but not yet saved was silently dropped.
  // So the console remembers the hashes it wrote and lets their events pass by.
  var ownHashes = [];
  function setHash(next) {
    if (location.hash === next) return;
    ownHashes.push(next);
    location.hash = next;
  }
  function onHashChange(e) {
    var own = ownHashes.indexOf(new URL(e.newURL).hash);
    if (own !== -1) { ownHashes.splice(own, 1); return; }
    routeFromHash();   // back/forward, or a link: someone else changed the URL
  }
  function routeFromHash() {
    var raw = (location.hash || "").replace(/^#\/?/, "");
    var parts = raw.split("/").filter(Boolean);
    if (parts[0] === "shape" && parts[1]) {
      current = "board";
      renderNav();
      syncChrome();
      return openShape(decodeURIComponent(parts[1]), { fromHash: true });
    }
    // An old #/overview link still lands on the charts, which now live under Trends.
    var id = parts[0] === "overview" ? "trends" : parts[0];
    var known = ROUTES.filter(function (r) { return r.id === id; })[0];
    go(known ? known.id : "needs", { fromHash: true });
  }

  // Unmissable and permanent. Someone who lands here from a link must not be able to
  // mistake this for their own data. The markup ships in the page and is only revealed
  // here, so it is on screen before any of this script runs.
  function showDemoBanner() {
    document.getElementById("demobartext").textContent = tech
      ? "Read-only. Six failures generated by the real StepStitch pipeline "
        + "(scrubber, scorer, compiler, verdict rules). No real user data exists here, "
        + "and nothing on this page can be changed."
      : "Everything here is made up. It is a working copy of the real console, filled "
        + "with example failures so you can look around. Nothing can be changed.";
    document.getElementById("demobar").hidden = false;
  }

  // ---- boot -----------------------------------------------------------------------------
  renderNav();
  syncChrome();
  if (DEMO) {
    showDemoBanner();
    // There is no credential to disconnect from, and no agent token can be issued here.
    document.getElementById("tokenbtn").hidden = true;
  }
  if (token) {
    loadStatus();
    // The guide loads beside the first view; views that depend on it wait for it.
    guideReady = loadGuide().then(function () { renderNav(); attachGuide(); });
    // Deep links: a failure has a URL, so it can be shared, bookmarked and reloaded.
    window.addEventListener("hashchange", onHashChange);
    routeFromHash();
  } else { renderGate(); }
})();
</script>
</body>
</html>
"""
