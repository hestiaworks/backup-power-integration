/**
 * Backup power — the page.
 *
 * One file, one shadow root, no build step, ported from the canvas design "Backup Power Module"
 * (v70; the source of truth for layout, wording and state colours). It reads everything over
 * backup_power/*. The kits — Settings, Chart, Period picker, Links and the phone header — are
 * copied byte for byte from the Underfloor heating page (tools/check_kits.py compares them).
 *
 * Two rules of the stylesheet, kept from room_thermostat:
 *   1. A border is ALWAYS var(--line), never var(--accent).
 *   2. Accent as text is var(--accent-ink), never var(--accent).
 * Planned is orange (var(--c-plan)), the power off is blue (var(--c-off)), the battery green-blue (var(--c-batt)).
 */

const FONT_FACES = `
@font-face { font-family:Barlow; font-style:normal; font-weight:400; font-display:swap;
  src:url('/backup_power/frontend/fonts/barlow-400.woff2') format('woff2'); }
@font-face { font-family:Barlow; font-style:normal; font-weight:500; font-display:swap;
  src:url('/backup_power/frontend/fonts/barlow-500.woff2') format('woff2'); }
@font-face { font-family:Barlow; font-style:normal; font-weight:600; font-display:swap;
  src:url('/backup_power/frontend/fonts/barlow-600.woff2') format('woff2'); }
@font-face { font-family:Barlow; font-style:normal; font-weight:700; font-display:swap;
  src:url('/backup_power/frontend/fonts/barlow-700.woff2') format('woff2'); }
@font-face { font-family:'Roboto Mono'; font-style:normal; font-weight:400 500; font-display:swap;
  src:url('/backup_power/frontend/fonts/roboto-mono-latin.woff2') format('woff2'); }`;

// @font-face inside a shadow root is ignored by Chromium, so the faces go in the document.
const installFonts = () => {
  const id = "backup-power-fonts";
  if (document.getElementById(id)) return;
  const style = document.createElement("style");
  style.id = id;
  style.textContent = FONT_FACES;
  document.head.appendChild(style);
};

// Today and tomorrow: a time label's width, and the bar widths its hiding is worked out for.
const TL_LW = 64, TL_MIN = 120, TL_MAX = 1600, TL_STEP = 20;
const STYLES = `
.bp{--canvas:#0E1012;--surface:#171B1F;--raised:#242B33;--wash:#33200F;--ink:#F2F5F7;--muted:#949CA3;--disabled:#4A5158;--line:#2F373E;--accent:#F36D21;--accent-ink:#FF9455;--on-accent:#0E1012;--danger:#D24A3F;--ok:#34C759;--ok-wash:#12301E;--pending:#FF9500;--c-flow:#F36D21;--c-return:#5B9BEF;--c-set:#F2F5F7;--c-flame:#FF9500;--c-base:#3A434C;--c-hw:#B08CF0;--danger-wash:#3A1714;--c-fsup:#E0B84A;--c-fret:#4FB3A0;
--c-plan:#FF9500;--c-off:#5B9BEF;--c-batt:#4FB3A0;
min-height:100%;background:var(--canvas);color:var(--ink);font:400 14px/1.5 Barlow,system-ui,sans-serif;font-variant-numeric:tabular-nums}
.bp.light{--canvas:#EFF1EE;--surface:#FFFFFF;--raised:#E4E7E2;--wash:#FFE4D4;--ink:#14171A;--muted:#636A65;--disabled:#A8ADA6;--line:#C7CCC6;--accent-ink:#C9560F;--on-accent:#FFFFFF;--danger:#C0392B;--ok:#147A4D;--ok-wash:#DFF7EB;--c-return:#2E6FE0;--c-set:#14171A;--c-flame:#D97A00;--c-base:#C9CEC8;--c-hw:#7A4FD0;--danger-wash:#FBE3E0;--c-fsup:#A8780A;--c-fret:#1F8A75;
--c-plan:#D97A00;--c-off:#2E6FE0;--c-batt:#1F8A75}
.bp *,.bp *::before,.bp *::after{box-sizing:border-box}
.bp{container:page / inline-size}
.bp button,.bp input,.bp select{font-family:Barlow,system-ui,sans-serif;font-variant-numeric:tabular-nums}
.appbar{min-height:calc(56px + env(safe-area-inset-top, 0px));display:flex;flex-wrap:wrap;align-items:center;gap:12px;padding:env(safe-area-inset-top, 0px) 32px 0;border-bottom:1px solid var(--line)}
.mark{width:8px;height:8px;background:var(--accent);flex:none}
.appname{font:700 15px/1 Barlow}
.spacer{flex:1}
.id{font:500 12px/1.4 'Roboto Mono',monospace;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tabs{height:44px;display:flex;padding:0 32px;border-bottom:1px solid var(--line);overflow-x:auto}
.tabs button{height:100%;border:0;border-radius:0;background:transparent;color:var(--muted);padding:0 16px;font:600 14px/1 Barlow;cursor:pointer}
.tabs button:hover{color:var(--ink)}
.tabs button.active{color:var(--ink);box-shadow:inset 0 -2px 0 var(--accent)}
.btn{height:36px;padding:0 16px;display:inline-flex;align-items:center;gap:8px;border:1px solid var(--line);border-radius:2px;background:var(--raised);color:var(--ink);font:600 14px/1 Barlow;cursor:pointer;white-space:nowrap}
.btn.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent)}
.btn.quiet{background:transparent;border-color:transparent;color:var(--muted)}
.btn.sm{height:28px;padding:0 12px;font-size:13px}
.btn:focus-visible,.tabs button:focus-visible,.seg button:focus-visible,.bp input:focus-visible,.bp select:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.btn:disabled{opacity:.45;cursor:default}
main{max-width:1180px;margin:0 auto;padding:32px;display:flex;flex-direction:column;gap:32px}
section{min-width:0}
.sl{font:600 11px/1 Barlow;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin-bottom:12px;height:14px;display:flex;align-items:center;gap:10px;white-space:nowrap;overflow:hidden}
.sl .est{letter-spacing:0;text-transform:none;font-weight:400;font-size:12px;overflow:hidden;text-overflow:ellipsis}
.band{border:1px solid var(--line);background:var(--surface)}
.band > * + *{border-top:1px solid var(--line)}
.band > .legend,.band > .chartnote{border-top:0}
.row{min-height:44px;display:flex;align-items:center;gap:12px;padding:8px 20px}
.row.tall{min-height:60px;padding:12px 20px}
.row.tall .grow{display:flex;flex-direction:column;gap:4px}
.row > .val{flex:none;text-align:right}
.row .grow{flex:1;min-width:0}
.row .sub{font:400 13px/1.4 Barlow;color:var(--muted)}
.status{flex:none;padding:5px 10px;border-radius:999px;font:600 11px/1 Barlow;letter-spacing:.12em;text-transform:uppercase}
.status.online{background:var(--ok-wash);color:var(--ok)}
.status.waiting{background:var(--wash);color:var(--pending)}
.status.offline{background:var(--raised);color:var(--muted)}
.status.critical{background:var(--danger-wash);color:var(--danger)}
.status.sev{min-width:84px;text-align:center}
.read.warnv{color:var(--pending)}
.bp.light .read.warnv{color:#A85A00}
.grid{display:grid;gap:1px;background:var(--line);border:1px solid var(--line)}
.g4{grid-template-columns:repeat(4,minmax(0,1fr))}
.cell{background:var(--surface);padding:16px 20px;display:flex;flex-direction:column;gap:6px;min-width:0}
.g4>.cell:last-child:nth-child(4n+1){grid-column:1 / -1}
.g4>.cell:last-child:nth-child(4n+2){grid-column:span 3}
.g4>.cell:last-child:nth-child(4n+3){grid-column:span 2}
.lbl{font:600 11px/1 Barlow;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.big{font:700 30px/1.1 Barlow}
.read{font:700 20px/1.2 Barlow}
.unit{font:600 15px/1 Barlow;color:var(--muted);margin-left:2px}
.small{font:400 13px/1.45 Barlow;color:var(--muted)}
.meter{height:6px;background:var(--raised);position:relative;margin-top:4px}
.meter > div{position:absolute;inset:0 auto 0 0;background:var(--c-batt)}
.meter .mk{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--muted)}
.meter .mk.a,.mkey i.a{background:var(--accent-ink)}.meter .mk.b,.mkey i.b{background:var(--ink)}
.mkey{display:flex;flex-wrap:wrap;gap:2px 14px;font-size:12px;color:var(--muted)}.mkey > span{white-space:nowrap}
.mkey i{display:inline-block;width:3px;height:11px;margin-right:6px;vertical-align:-1px}
.cell .big.old{color:var(--muted)}.meter.old{opacity:.45}
.oldtag{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:600;color:var(--c-flame)}
.oldtag::before{content:"";width:7px;height:7px;border-radius:50%;background:var(--c-flame);flex:none}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:2px;overflow:hidden}
.seg button{height:32px;border:0;border-right:1px solid var(--line);background:var(--surface);color:var(--muted);padding:0 14px;font:600 13px/1 Barlow;cursor:pointer}
.seg button:last-child{border-right:0}
.seg button.on{background:var(--accent);color:var(--on-accent)}
.seg.zoom button{min-width:36px;font-size:16px;padding:0 10px}
.seg.zoom button:disabled,.pnav:disabled{color:var(--disabled);cursor:default}
.toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:12px}
.dd{position:relative;display:inline-block}
.dd-btn{height:36px;padding:0 32px 0 12px;background:var(--canvas);border:1px solid var(--line);border-radius:2px;font:500 14px/1 Barlow,sans-serif;color:var(--ink);position:relative;white-space:nowrap;cursor:pointer;text-align:left}
.dd-btn::after{content:'▾';position:absolute;right:12px;top:50%;transform:translateY(-50%);color:var(--muted)}
.dd-btn:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.dd-scrim{position:fixed;inset:0;z-index:19}
.dd-menu{position:absolute;top:calc(100% + 4px);left:0;min-width:100%;z-index:20;background:var(--raised);border:1px solid var(--line);border-radius:2px;padding:4px 0;box-shadow:0 8px 24px rgba(0,0,0,.35)}
.bp.light .dd-menu{box-shadow:0 8px 24px rgba(0,0,0,.12)}
.dd-opt{display:flex;align-items:center;gap:12px;width:100%;height:36px;padding:0 16px 0 36px;position:relative;color:var(--ink);white-space:nowrap;cursor:pointer;border:0;background:none;font:400 14px/1 Barlow;text-align:left}
.dd-opt:hover{background:var(--surface)}
.dd-opt.on{background:var(--wash);box-shadow:inset 3px 0 0 var(--accent)}
.dd-opt.on::before{content:'✓';position:absolute;left:14px;color:var(--accent-ink)}
.dd-opt .meta{margin-left:auto;color:var(--muted);font:500 12px/1 'Roboto Mono',monospace}
.check{display:inline-flex;align-items:center;gap:8px;font:400 13px/1 Barlow;color:var(--ink);cursor:pointer}
.check input{width:16px;height:16px;accent-color:#F36D21;margin:0}
.tog{flex:none;display:inline-flex;align-items:center;gap:10px;background:none;border:0;padding:0;cursor:pointer;color:var(--ink);font:600 13px/1 Barlow}
.tog .track{position:relative;width:44px;height:26px;border-radius:13px;background:var(--raised);border:1px solid var(--line);transition:background .15s}
.tog .track::after{content:"";position:absolute;top:2px;left:2px;width:20px;height:20px;border-radius:50%;background:var(--muted);transition:transform .15s,background .15s}
.tog.on .track{background:var(--accent);border-color:var(--accent)}
.tog.on .track::after{transform:translateX(18px);background:var(--on-accent)}
.tog:focus-visible .track{outline:2px solid var(--accent);outline-offset:2px}
.pbar{position:relative;gap:10px}
.pgroup{display:inline-flex;gap:4px;align-items:center}
.pnav{width:36px;padding:0;justify-content:center;font-size:16px}
.pbtn{min-width:0;font-weight:600}
.lg{display:inline-flex;align-items:center;gap:6px;background:none;border:1px solid var(--line);border-radius:2px;padding:4px 8px;color:var(--muted);font:400 12px/1 Barlow;cursor:pointer}
.lg.off{opacity:.55;text-decoration:line-through}
.lg:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.legend{display:flex;flex-wrap:wrap;gap:16px;padding:0 20px 14px;font:400 12px/1 Barlow;color:var(--muted);align-items:center}
.legend span{display:inline-flex;align-items:center;gap:6px}
.sw{width:14px;height:3px;display:inline-block}
.sw.box{height:10px;width:10px}
.sw.dash{background:none;border-top:2px dashed var(--muted);height:0}
.form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px;padding:20px}
.marea{min-width:0}.marea .dd{display:block}.marea .dd-btn{width:100%;overflow:hidden;text-overflow:ellipsis}
.row.mdev{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr) auto minmax(0,150px) 64px auto;gap:10px;align-items:center}
@container page (max-width:760px){.row.mdev{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.row.mdev > .small{text-align:right}}
.field{display:flex;flex-direction:column;gap:6px;min-width:0}
.field .fl{font:600 12px/1 Barlow;color:var(--muted)}
.field .hint{font:400 12px/1.5 Barlow;color:var(--muted)}
.inp{height:36px;padding:0 10px;border:1px solid var(--line);border-radius:2px;background:var(--canvas);color:var(--ink);font:400 14px/1 Barlow;width:100%}
.save-state{font:400 13px/1.2 Barlow;color:var(--muted);white-space:nowrap}
.save-state.dirty{color:var(--accent-ink)}
.save-state.ok{color:var(--ok)}
.save-state.bad{color:var(--danger);text-decoration:underline;cursor:pointer;white-space:normal;max-width:260px}
.stp{display:inline-flex;align-items:stretch;flex:none;border:1px solid var(--line);border-radius:2px;background:var(--canvas)}
.stp .inp{border:0;border-radius:0;width:64px;text-align:center;padding:0 4px}
.stp .sb{width:34px;height:36px;border:0;background:var(--raised);color:var(--ink);font:500 18px/1 Barlow;cursor:pointer;touch-action:manipulation}
.stp .sb:first-child{border-right:1px solid var(--line)}
.stp .sb:last-child{border-left:1px solid var(--line)}
.inpu{display:flex;align-items:center;gap:8px}
.inpu .inp{width:96px}
.dim{opacity:.5;pointer-events:none}
.confirm{display:flex;flex-wrap:wrap;align-items:center;gap:12px;padding:14px 20px;background:var(--wash)}
.confirm .grow{flex:1 1 220px}
.notlinked{display:flex;align-items:center;gap:12px;padding:14px 20px;border:1px dashed var(--line);color:var(--muted);font:400 13px/1.4 Barlow}
.info-wrap{position:relative;display:inline-flex;align-items:center;vertical-align:middle;margin-left:6px;flex:none}
.info{position:relative;width:20px;height:20px;padding:0;border:1px solid var(--line);border-radius:50%;background:transparent;color:var(--muted);font:600 12px/1 Barlow,sans-serif;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;flex:none}
.info::before{content:'';position:absolute;inset:-12px}
.info:hover{color:var(--ink);border-color:var(--muted)}
.info:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.info-pop{position:absolute;top:calc(100% + 8px);left:-8px;z-index:20;width:max-content;max-width:min(300px,calc(100vw - 32px));background:var(--raised);border:1px solid var(--line);border-radius:2px;padding:12px 14px;box-shadow:0 8px 24px rgba(0,0,0,.35);font:400 13px/1.45 Barlow,sans-serif;color:var(--ink);letter-spacing:0;text-transform:none;white-space:normal;text-align:left}
.bp.light .info-pop{box-shadow:0 8px 24px rgba(0,0,0,.12)}
.info-pop b{display:block;font:600 14px/1.3 Barlow,sans-serif;margin-bottom:4px}
.codeline{display:flex;align-items:center}
.code{flex:none;font:500 13px/1 'Roboto Mono',monospace;color:var(--ink)}
.mono{font:400 12px/1.4 'Roboto Mono',monospace;color:var(--muted);overflow-wrap:anywhere}
.optional{font:400 12px/1 Barlow;color:var(--muted);margin-left:6px}
.col-read{flex:none;font:700 17px/1.2 Barlow;white-space:nowrap}
.picker{padding:12px 16px;display:flex;flex-direction:column;gap:8px;background:var(--canvas)}
.pk-results{max-height:220px;overflow:auto;border:1px solid var(--line)}
.pk-results button{display:flex;flex-direction:column;align-items:flex-start;gap:2px;width:100%;padding:8px 12px;border:0;border-top:1px solid var(--line);background:none;color:var(--ink);text-align:left;cursor:pointer;font:400 14px/1.3 Barlow}
.pk-results button:first-child{border-top:0}
.pk-results button.on{background:var(--wash)}
.pk-results small{font:400 11px/1.3 'Roboto Mono',monospace;color:var(--muted)}
.log{align-items:flex-start}
.log .time{flex:none;width:44px;padding-top:2px;font:500 13px/1.4 'Roboto Mono',monospace;color:var(--muted)}
.log .src{flex:none;width:120px;text-align:right;padding-top:2px}
.kpinote{margin-top:10px}

/* Chart kit look (as Boiler) */
.bc{--gl:34px;--gr:84px;padding:16px 20px 12px}
.bc-top{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;margin-bottom:10px}
.bc-top .small{flex:1 1 260px;min-width:0}
.bc-ctl{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.bc-read{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px;min-height:40px;padding:8px 12px;background:var(--canvas);border:1px solid var(--line);margin-bottom:14px;font:400 13px/1.3 Barlow}
.bc-t{font:500 13px/1 'Roboto Mono',monospace;color:var(--ink)}
.bc-v{display:inline-flex;align-items:center;gap:6px;color:var(--muted);white-space:nowrap}
.bc-v b{color:var(--ink);font-weight:600}
.bc-p{position:relative;margin:0 var(--gr) 16px var(--gl)}
.bc-p svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.bc-rl{position:absolute;left:calc(100% + 8px);transform:translateY(-50%);font:600 11px/1 Barlow;white-space:nowrap}
.ylab{position:absolute;left:-34px;width:28px;text-align:right;font:400 11px/1 Barlow;color:var(--muted);transform:translateY(-50%)}
.bc-xax{position:relative;height:14px;margin:8px var(--gr) 0 var(--gl);font:400 11px/1 Barlow;color:var(--muted)}
.bc-xax span{position:absolute;top:0;white-space:nowrap;transform:translateX(-50%)}
.bc-span{position:absolute;top:0;bottom:0;background:var(--c-off);opacity:.18}
.bc-snap{position:absolute;inset:0;display:flex;z-index:3}
.bc-snap button{flex:1;min-width:0;border:0;background:transparent;padding:0;cursor:crosshair}
.bc-snap button:hover{background:rgba(127,127,127,.08)}
.bc-snap button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.bc-x{position:absolute;top:0;bottom:0;width:0;border-left:1px dashed var(--ink);opacity:.6;pointer-events:none;z-index:2}

/* Backup power: next outage card */
.nx{border:1px solid var(--line);background:var(--surface);padding:20px;display:flex;flex-wrap:wrap;align-items:center;gap:12px 24px}
.nx.warn{box-shadow:inset 4px 0 0 var(--pending)}
.nx.crit{box-shadow:inset 4px 0 0 var(--danger)}
.nx.back{box-shadow:inset 4px 0 0 var(--muted)}
.nx .when{display:flex;flex-direction:column;gap:6px;flex:1 1 300px;min-width:0}
.nx .time{font:700 36px/1.05 Barlow}
.nx.warn .time{color:var(--pending)}
.nx.crit .time{color:var(--danger)}
.nx .facts{display:flex;flex-direction:column;gap:6px;flex:1 1 280px;min-width:0;font:400 14px/1.45 Barlow}
.nx .facts b{font-weight:600}
.nx .shift{font:400 12px/1.45 Barlow;color:var(--muted)}
.nx-warn{display:flex;align-items:center;gap:10px;padding:10px 20px;border:1px solid var(--line);border-top:0;background:var(--wash);color:var(--ink);font:400 13px/1.45 Barlow}

/* Backup power: the question (as a Home Assistant card) */
.askq{border:1px solid var(--line);background:var(--surface);padding:16px 20px;display:flex;flex-direction:column;gap:12px}
.askq.out{box-shadow:inset 4px 0 0 var(--danger)}
.askq.idle{box-shadow:inset 4px 0 0 var(--pending)}
.askq .qhead{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px}
.askq .qtitle{font:600 18px/1.3 Barlow;flex:1 1 260px;min-width:0}
.askq .clock{flex:none;display:flex;align-items:baseline;gap:8px}
.askq .clock b{font:700 28px/1 'Roboto Mono',monospace}
.askq.out .clock b{color:var(--danger)}
.askq.idle .clock b{color:var(--pending)}
.askq .qbar{height:4px;background:var(--raised);position:relative}
.askq .qbar > div{position:absolute;inset:0 auto 0 0}
.askq.out .qbar > div{background:var(--danger)}
.askq.idle .qbar > div{background:var(--pending)}
.askq .qbtns{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.askq .qbtns .btn{height:40px;padding:0 20px}
.answered{display:flex;align-items:center;gap:12px;padding:12px 20px;border:1px solid var(--line);background:var(--surface);box-shadow:inset 4px 0 0 var(--ok);font:400 14px/1.45 Barlow}

/* Backup power: 24 h timelines */
.tl{padding:16px 20px 14px;display:flex;flex-direction:column;gap:14px}
.tl-row{display:grid;grid-template-columns:84px minmax(0,1fr);gap:12px;align-items:center}
.tl-day{font:600 13px/1.2 Barlow}
.tl-day small{display:block;font:400 12px/1.3 Barlow;color:var(--muted)}
.tl-bar{position:relative;height:28px;background:var(--raised)}
.tl-plan{position:absolute;top:0;bottom:0;border:2px solid var(--c-plan);background:repeating-linear-gradient(135deg,transparent 0 5px,rgba(255,149,0,.22) 5px 8px)}
.tl-off{position:absolute;top:7px;bottom:7px;background:var(--c-off)}
.tl-now{position:absolute;top:-4px;bottom:-4px;width:2px;background:var(--ink);z-index:2}
.tl-now span{position:absolute;bottom:calc(100% + 2px);left:50%;transform:translateX(-50%);font:600 10px/1 Barlow;letter-spacing:.08em;text-transform:uppercase;color:var(--ink);white-space:nowrap}
.tl-grid{position:absolute;top:0;bottom:0;width:1px;background:var(--line)}
.tl-ax{position:relative;height:14px;margin-left:96px;font:400 11px/1 Barlow;color:var(--muted)}
.tl-ax span{position:absolute;transform:translateX(-50%);white-space:nowrap}
.tl-ax span:first-child{transform:none}
.tl-ax span:last-child{transform:translateX(-100%)}
.tl-txt{grid-column:2;font:400 13px/1.45 Barlow;color:var(--muted)}
.tl-bar{margin-top:18px}
.tl-bar.has-now{margin-top:34px}
.tl-bar.has-off{margin-bottom:18px}
.tl-labs{position:absolute;left:0;right:0;bottom:calc(100% + 3px);height:14px;pointer-events:none;container-type:inline-size}
.tl-labs.off{bottom:auto;top:calc(100% + 3px)}
.tl-lab{position:absolute;top:0;width:${TL_LW}px;text-align:center;font:500 11px/14px Barlow;color:var(--c-plan);white-space:nowrap}
.tl-labs.off .tl-lab{color:var(--c-off)}
${Array.from({ length: (TL_MAX - TL_MIN) / TL_STEP + 2 }, (_, i) => TL_MIN + i * TL_STEP).map((w) => `@container (max-width:${w - 1}px){.tl-lab.hw-${w}{visibility:hidden}}`).join("\n")}
.tl-hit{cursor:pointer;outline:none}
.tl-hit:focus-visible{box-shadow:0 0 0 2px var(--ink)}
.tl-off.tl-hit{z-index:1}
.tl-pop{display:none;position:absolute;top:calc(100% + 8px);left:50%;transform:translateX(-50%);z-index:5;padding:6px 10px;background:var(--surface);border:1px solid var(--line);box-shadow:0 4px 14px rgba(0,0,0,.4);font:500 12px/1.35 Barlow;color:var(--ink);white-space:nowrap;pointer-events:none}
.tl-pop.l{left:0;transform:none}
.tl-pop.r{left:auto;right:0;transform:none}
.tl-off .tl-pop{top:calc(100% + 15px)}
.tl-hit.picked>.tl-pop,.tl-hit:focus-visible>.tl-pop{display:block}
@media (hover:hover){.tl-hit:hover>.tl-pop{display:block}}
.tl-cur{position:absolute;top:-3px;bottom:-3px;width:1px;background:var(--muted);pointer-events:none;z-index:3}
.tl-cur span{position:absolute;top:calc(100% + 2px);left:50%;transform:translateX(-50%);padding:1px 4px;background:var(--surface);font:500 11px/1.2 Barlow;color:var(--ink);white-space:nowrap}
.tl-now span{bottom:calc(100% + 20px)}
.tl-txt b{color:var(--ink);font-weight:600}

/* Backup power: history bars */
.ob{padding:16px 20px 12px}
.ob-plot{position:relative;height:170px;margin-left:34px;display:flex;align-items:flex-end;gap:10px}
.ob-day{flex:1;min-width:0;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;position:relative}
.ob-stack{width:56%;max-width:30px;display:flex;flex-direction:column-reverse}
.ob-stack .p{background:var(--c-plan)}
.ob-stack .u{background:var(--c-off)}
.ob-val{font:600 11px/1 Barlow;color:var(--ink);margin-bottom:4px;white-space:nowrap}
.ob-miss{position:absolute;bottom:-1px;width:12px;height:12px;border:2px solid var(--c-plan);transform:translateY(50%) rotate(45deg);background:var(--surface)}
.ob-days{display:flex;gap:10px;margin:10px 0 0 34px;font:400 11px/1.3 Barlow;color:var(--muted)}
.ob-days > div{flex:1;min-width:0;text-align:center}
.ob-y{position:absolute;left:-34px;width:28px;text-align:right;font:400 11px/1 Barlow;color:var(--muted);transform:translateY(50%)}
.ob-gl{position:absolute;left:0;right:0;height:1px;background:var(--line)}

/* Backup power: outage list */
.ol{display:grid;grid-template-columns:76px 108px 72px 112px minmax(0,1fr) 72px;align-items:center;gap:12px;padding:10px 20px;font:400 14px/1.4 Barlow}
.ol.head{min-height:36px;font:600 11px/1 Barlow;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.ol .t{font:500 13px/1.4 'Roboto Mono',monospace}
.ol .r{text-align:right}
.ol .status{justify-self:start}

/* Backup power: settings extras */
.found{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;padding:12px 20px;background:var(--ok-wash);font:400 14px/1.45 Barlow}
.found b{font-weight:600}
.snip{margin:0;padding:12px 14px;background:var(--canvas);border:1px solid var(--line);font:400 12px/1.6 'Roboto Mono',monospace;color:var(--ink);white-space:pre-wrap;overflow-wrap:anywhere}
.who{display:flex;flex-direction:column;gap:12px;padding:16px 20px}
.who .check{align-items:flex-start;line-height:1.4}
.who .check input{margin-top:2px}
.who .check span small{display:block;font:400 12px/1.4 Barlow;color:var(--muted)}
.pn{border:0;margin:-4px 0 0 24px;padding:0;min-width:0;display:flex;flex-direction:column;gap:10px}
.pn.dim{opacity:.45}
.pn>legend.sub{padding:0;margin-bottom:2px;font:600 12px/1.3 Barlow,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.pn-mode{display:flex;flex-wrap:wrap;gap:8px 20px}
.pn-list{display:flex;flex-wrap:wrap;gap:8px 20px;padding:10px 12px;background:var(--canvas);border:1px solid var(--line)}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.evrow{display:flex;flex-direction:column;gap:10px;padding:16px 20px}
.devw > .picker{border-top:1px solid var(--line)}

/* Linked modules (same on every module page) */
.sl.lk-sl{gap:10px;height:auto;min-height:20px;overflow:visible;flex-wrap:wrap;white-space:normal}
.lk-iw{position:relative;display:inline-flex;align-items:center;letter-spacing:0;text-transform:none}
.lk-i{width:20px;height:20px;padding:0;border-radius:50%;border:1px solid var(--line);background:transparent;color:var(--muted);font:600 12px/1 Barlow,sans-serif;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;position:relative}
.lk-i::before{content:'';position:absolute;inset:-12px}
.lk-i:hover,.lk-i[aria-expanded="true"]{border-color:var(--accent);color:var(--accent-ink)}
.lk-i:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.lk-pop{position:absolute;top:calc(100% + 8px);left:-8px;z-index:30;width:max-content;max-width:min(320px,calc(100vw - 32px));background:var(--raised);border:1px solid var(--line);border-radius:2px;padding:12px 14px;display:flex;flex-direction:column;gap:6px;font:400 13px/1.45 Barlow,sans-serif;color:var(--ink);white-space:normal;text-align:left;box-shadow:0 8px 24px rgba(0,0,0,.35)}
.lk-pop b{font-weight:600}
.lk-row{display:flex;flex-direction:column;gap:10px;padding:16px 20px}
.lk-row + .lk-row{border-top:1px solid var(--line)}
.lk-head{display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px}
.lk-name{font:600 15px/1.2 Barlow}
.lk-pill{min-width:0}
.lk-flows{display:flex;flex-direction:column;gap:6px}
.lk-flows.off{opacity:.6}
.lk-flow{display:grid;grid-template-columns:170px minmax(0,1fr);gap:12px;font:400 14px/1.45 Barlow;color:var(--ink)}
.lk-dir{font:600 12px/1.6 Barlow;color:var(--muted)}
.lk-note{font:400 13px/1.45 Barlow;color:var(--pending)}
.lk-facts{display:flex;flex-wrap:wrap;gap:4px 16px;font:400 12px/1.4 Barlow;color:var(--muted)}
.lk-facts span + span::before{content:'·';margin-right:16px;margin-left:-8px;color:var(--disabled)}
.lk-confirm{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;padding:12px 14px;background:var(--wash);box-shadow:inset 3px 0 0 var(--accent)}
.lk-ct{flex:1 1 280px;display:flex;flex-direction:column;gap:4px;font:400 13px/1.45 Barlow;color:var(--ink)}
.lk-ct b{font-weight:600;font-size:14px}
.lk-cb{display:flex;gap:8px;margin-left:auto}
.btn.lk-unlink{background:transparent;border-color:var(--danger);color:var(--danger)}
.dw-top{padding:18px 20px 16px;display:flex;flex-direction:column;gap:12px}
.dw-sum{display:flex;align-items:baseline;gap:8px 24px;flex-wrap:wrap}
.dw-sum b{font-weight:600;color:var(--ink)}
.dw-sum b.oth{color:var(--pending)}
.dw-split{height:10px;display:flex;gap:2px;background:var(--raised)}
.dw-split > i{display:block}
.dw-k{background:var(--c-fret)}
.dw-u,.dw-bar > i.dw-u{background:repeating-linear-gradient(135deg,var(--pending) 0 4px,var(--wash) 4px 8px)}
.dw-row{display:grid;grid-template-columns:minmax(0,2.3fr) minmax(0,1.1fr) minmax(0,2.2fr) 84px 230px 36px;align-items:center;column-gap:16px;padding:10px 20px;min-height:36px;font:400 14px/1.4 Barlow}
.dw-row.head{padding:10px 20px;font:600 11px/1 Barlow;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.dw-row .nm{font-weight:500;min-width:0;overflow-wrap:anywhere;display:flex;align-items:center;gap:8px}
.dw-row .nmt{display:flex;flex-direction:column;min-width:0}
.dw-row .w{text-align:right;font:700 16px/1 Barlow}
.dw-row.head .w{font:inherit}
.dw-row .how{font:400 12px/1.3 Barlow;color:var(--muted)}
.dw-row .how.unk{color:var(--pending)}
.dw-bar{height:8px;background:var(--raised)}
.dw-bar > i{display:block;height:100%;background:var(--c-fret)}
.dw-bar > i.lr{background:repeating-linear-gradient(90deg,var(--c-fret) 0 6px,transparent 6px 8px)}
.dw-row.oth{background:var(--wash)}
.dw-row.oth .nm{font-weight:600}
.dw-row.oth .w{color:var(--pending)}
.dw-row .sub{font:400 12px/1.4 Barlow;color:var(--muted)}
.dw-foot{display:flex;align-items:center;gap:12px;padding:12px 20px;font:400 13px/1.4 Barlow;color:var(--muted)}
.dw-foot .grow{flex:1;min-width:0}
.dw-row .area-m{display:none}
.dw-row.idle{grid-template-columns:minmax(0,2.3fr) minmax(0,1.1fr) 130px 84px minmax(0,280px)}
.dw-row .st{font:600 13px/1.3 Barlow;color:var(--muted)}
.dw-row .st.on{color:var(--ok)}
.dw-row.oth .sub{color:var(--ink);font-size:13px}
.dw-row .lnk,.dw-row .area-m .lnk{padding:0;border:0;background:none;color:var(--accent-ink);font:inherit;text-decoration:underline;cursor:pointer}
.dw-item > .dw-row.oth{background:var(--wash)}
.dw-chev{width:24px;height:24px;flex:none;border:1px solid var(--line);background:var(--raised);color:var(--muted);font-size:14px;line-height:1;cursor:pointer;padding:0}
.dw-each{padding:0 20px 12px 52px;display:flex;flex-wrap:wrap;gap:6px 18px;font:400 13px/1.4 Barlow;color:var(--muted)}
.dw-more{position:relative}
.dw-dots{width:32px;height:32px;border:1px solid var(--line);background:var(--surface);color:var(--muted);cursor:pointer;padding:0;display:grid;place-items:center}
.dd-menu.dw-menu{left:auto;right:0;min-width:220px}
.dw-menu .dd-opt{padding:0 16px}
.dw-head{display:flex;align-items:center;justify-content:space-between;gap:12px 20px;flex-wrap:wrap}
.dw-note{text-align:right;flex:1 1 260px}
.dw-tt{font:600 15px/1.3 Barlow}
.dw-notes{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;font:400 13px/1.45 Barlow;color:var(--muted)}
.dw-notes b{color:var(--ink);font-weight:600}
.dv-row{display:grid;grid-template-columns:minmax(0,1fr) 210px 210px 44px;column-gap:16px;align-items:center;padding:10px 20px}
.dv-row.dev{padding-left:42px}
.dv-row.head{padding:10px 20px;font:600 11px/1 Barlow;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.dv-nm{display:flex;flex-direction:column;gap:2px;min-width:0}
.dv-t{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-weight:500;overflow-wrap:anywhere}
.dv-nm .sub{font:400 13px/1.4 Barlow;color:var(--muted)}
.dv-nm .sub.warn{color:var(--pending)}
.dv-f .inp::placeholder{color:var(--muted);opacity:.7}
.dv-nm .sub + .sub{margin-top:0}
.chip{padding:2px 8px;border-radius:999px;background:var(--raised);color:var(--muted);font:600 11px/1.4 Barlow;white-space:nowrap}
.dv-f .dv-fl{display:none}
.dv-f .inpu .inp,.dv-f .stp .inp{width:56px}
.dv-meas{grid-column:span 2}
.dv-hide{width:36px;height:36px;border:1px solid var(--line);background:var(--surface);color:var(--muted);cursor:pointer;padding:0;display:grid;place-items:center}
.dv-group > * + *{border-top:1px solid var(--line)}
.dv-room{width:100%;min-height:44px;display:flex;align-items:center;gap:10px;padding:0 20px;border:0;background:var(--canvas);color:var(--ink);cursor:pointer;text-align:left;font:400 14px/1.3 Barlow}
.dv-room b{font-weight:600}
.dv-room .chev{width:12px;color:var(--muted)}
.dv-room .miss{margin-left:auto;font-size:13px;color:var(--pending)}
.dw-foot b{font-weight:600;color:var(--ink)}
.tab-w{margin-left:8px;font:600 12px/1 Barlow;color:var(--accent-ink)}
.log-seg{margin-left:auto}
.sl.withseg{height:auto;overflow:visible}
.row.log.each{padding-left:44px;background:var(--canvas)}
.row.log.each .grow > div:first-child{color:var(--muted)}
.log-day{padding:10px 20px;background:var(--canvas);font:600 12px/1.4 Barlow;color:var(--muted)}
.log .grp{margin-top:6px}
.qc-st{display:flex;align-items:center;gap:8px;margin-top:4px;font:400 13px/1.4 Barlow;color:var(--ink)}
.qc-dot{width:8px;height:8px;border-radius:50%;background:var(--disabled);flex:none}
.qc-dot.ok{background:var(--ok)}

@container page (max-width:760px){
 .dw-top,.dw-foot{padding-left:16px;padding-right:16px}
 .dw-row.head{display:none}
 .dw-row{grid-template-columns:minmax(0,1fr) auto 36px;grid-template-areas:"n w m" "b b b" "s s s";row-gap:6px;padding:12px 16px}
 .dw-row > .dw-more{grid-area:m}
 .dw-row.oth{grid-template-areas:"n w ." "b b b" "s s s"}
 .dw-row.oth > div:empty{display:none}
 .dw-each{padding:0 16px 12px 48px}
 .dw-note{text-align:left}
 .dw-notes{grid-template-columns:1fr}
 .dv-row,.dv-row.dev{grid-template-columns:minmax(0,1fr) minmax(0,1fr) 44px;grid-template-areas:"n n h" "a b b";row-gap:10px;padding:12px 16px}
 .dv-row > .dv-nm{grid-area:n}
 .dv-row > .dv-hide,.dv-row > span:last-child{grid-area:h;width:44px;height:44px;align-self:start}
 .dv-row > .f-on{grid-area:a}
 .dv-row > .f-off{grid-area:b}
 .dv-row > .dv-meas{grid-row:2;grid-column:1 / -1}
 .dv-row.head{display:none}
 .dv-f{display:flex;flex-direction:column;gap:4px}
 .dv-f .dv-fl{display:block;font:600 12px/1.3 Barlow;color:var(--muted)}
 .dv-f .stp .sb{width:36px;height:40px}
 .dv-row{align-items:start}
 .dv-f .inpu{flex-wrap:nowrap;gap:6px}
 .dv-f .stp .inp{width:44px}
 .dv-room{padding:0 16px}
 .dw-row .nm{grid-area:n}.dw-row .w{grid-area:w}.dw-row .dw-bar{grid-area:b;height:6px}
 .dw-row .area,.dw-row .how,.dw-row.oth .nm .sub{display:none}
 .dw-row .area-m{display:block;grid-area:s;font:400 12px/1.3 Barlow;color:var(--muted)}
 .dw-row.idle{grid-template-columns:minmax(0,1fr) auto;grid-template-areas:"n w" "s s"}
 .dw-row.idle .st{display:none}
 .row.log.each{padding-left:28px}
 .dw-row .area-m.unk{color:var(--pending)}
 .appbar,.tabs{padding-left:16px;padding-right:16px}
 .appbar{flex-wrap:nowrap;gap:8px}
 .appname{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
 .appbar .btn{flex:none}
 main{padding:20px 16px;gap:24px}
 .row,.row.tall{padding-left:16px;padding-right:16px}
 .row{flex-wrap:wrap}
 .row > .grow{flex:1 1 220px}
 .sl{height:auto;min-height:14px;white-space:normal;flex-wrap:wrap;row-gap:4px}
 .sl .est{line-height:1.4}
 .status{white-space:nowrap}
 .row.tall:has(> .status.sev){display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:12px;row-gap:6px;align-items:center}
 .row.tall:has(> .status.sev) > .status.sev{grid-column:1;grid-row:1;justify-self:start;min-width:0}
 .row.tall:has(> .status.sev) > .grow{grid-column:1 / -1;grid-row:2}
 .row.tall:has(> .status.sev) > :not(.status):not(.grow){grid-column:2;grid-row:1;justify-self:end}
 .g4{grid-template-columns:repeat(2,minmax(0,1fr))}
 .g4>.cell:last-child:nth-child(n){grid-column:auto}
 .g4>.cell:last-child:nth-child(2n+1){grid-column:1 / -1}
 .form{grid-template-columns:minmax(0,1fr);padding:16px}
 .cell{padding:14px 16px}
 .big{font-size:26px}
 .hide-sm{display:none}
 .save-state{display:none}
 .save-state.bad,.save-state.ok{display:inline;max-width:140px;white-space:normal}
 .log .src{display:none}
 .bc{--gr:62px;padding:14px 12px 10px}
 .bc-rl{font-size:10px}
 .nx{padding:16px}
 .nx .time{font-size:30px}
 .nx-warn{padding:10px 16px}
 .askq{padding:14px 16px}
 .askq .qbtns .btn{flex:1 1 120px;justify-content:center}
 .answered{padding:12px 16px}
 .tl{padding:14px 16px 12px}
 .tl-row{grid-template-columns:minmax(0,1fr)}
 .tl-txt{grid-column:1}
 .tl-ax{margin-left:0}
 .tl-pop{white-space:normal;width:max-content;max-width:220px}
 .tl-ax span.m{display:none}
 .ob{padding:14px 12px 10px}
 .ob-plot,.ob-days{gap:4px}
 .ob-val{font-size:10px}
 .ol{grid-template-columns:minmax(0,1fr) auto;gap:4px 12px;padding:12px 16px}
 .ol.head{display:none}
 .ol .t{grid-column:1;grid-row:1}
 .ol .status{grid-column:2;grid-row:1;justify-self:end}
 .ol .d{grid-column:1;grid-row:2;color:var(--muted);font-size:13px}
 .ol .len{grid-column:2;grid-row:2;text-align:right}
 .ol .ac{grid-column:1 / -1;font-size:13px;color:var(--muted)}
 .ol .r{grid-column:1 / -1;text-align:left;font-size:13px;color:var(--muted)}
 .found{padding:12px 16px}
 .who,.evrow{padding:14px 16px}
 .lk-row{padding:14px 16px}
 .lk-head > .btn{margin-left:auto}
 .lk-flow{grid-template-columns:minmax(0,1fr);gap:2px}
 .lk-facts span + span::before{display:none}
 .lk-facts{flex-direction:column}
}
.save-state{font:400 13px/1.2 Barlow,sans-serif;color:var(--muted);white-space:nowrap}
.save-state.dirty{color:var(--accent-ink)}
.save-state.ok{color:var(--ok)}
button.save-state.bad{border:0;background:none;padding:0;color:var(--danger);text-decoration:underline;cursor:pointer;white-space:normal;text-align:right;max-width:260px}
.btn:disabled{opacity:.45;cursor:default}
.stp{display:inline-flex;align-items:stretch;flex:none;border:1px solid var(--line);border-radius:2px;background:var(--canvas)}
.stp input.inp{border:0;border-radius:0;width:64px;min-width:0;text-align:center;padding:0 4px;-moz-appearance:textfield;appearance:textfield}
.stp .inp::-webkit-outer-spin-button,.stp .inp::-webkit-inner-spin-button{-webkit-appearance:none;margin:0}
.stp .sb{width:34px;min-height:36px;border:0;background:var(--raised);color:var(--ink);font:500 18px/1 Barlow,sans-serif;cursor:pointer;touch-action:manipulation;-webkit-user-select:none;user-select:none;padding:0}
.stp .sb:first-child{border-right:1px solid var(--line)}
.stp .sb:last-child{border-left:1px solid var(--line)}
.stp .sb:disabled{color:var(--disabled);cursor:default}
.stp .sb:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.stp.err{border-color:var(--danger)}
.inpu{flex-wrap:wrap}
.ferr{flex-basis:100%;font:400 13px/1.4 Barlow,sans-serif;color:var(--danger)}
@container page (max-width:760px){.save-state{display:none}.save-state.ok,button.save-state.bad{display:inline;max-width:150px}}
.notice{padding:12px 20px;border:1px solid var(--line);background:var(--wash);font:400 13px/1.5 Barlow;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.notice.error{background:var(--danger-wash);border-color:var(--danger)}
.notice.plain{background:var(--surface)}
.notice .grow{flex:1 1 260px;min-width:0}
.bp{--danger-ink:#E5675C}
.bp.light{--danger-ink:#B03328}
.sl .dz-tag{padding:5px 10px;border-radius:999px;background:var(--danger-wash);color:var(--danger-ink);letter-spacing:.12em}
.band.dz{border-color:var(--danger)}
.band.dz > * + *{border-top-color:var(--line)}
.dz-warn{display:flex;gap:12px;align-items:flex-start;padding:14px 20px;background:var(--danger-wash);font:400 13px/1.5 Barlow}
.band.dz > .dz-warn + *{border-top-color:var(--danger)}
.dz-warn svg,.dz-dlg svg{flex:none;color:var(--danger-ink)}
.dz-warn svg{margin-top:2px}
.bp.dz-layer{container-type:normal;min-height:0;background:none}
.dz-scrim{position:fixed;inset:0;z-index:30;background:rgba(5,6,7,.72);display:flex;align-items:center;justify-content:center;padding:16px}
.bp.light .dz-scrim{background:rgba(20,23,26,.45)}
.dz-dlg{width:480px;max-width:100%;background:var(--surface);border:1px solid var(--danger);border-radius:2px;box-shadow:0 16px 48px rgba(0,0,0,.5)}
.dz-dlg .dz-h{display:flex;gap:12px;align-items:flex-start;padding:20px 24px 8px;font:700 18px/1.3 Barlow}
.dz-dlg .dz-h svg{margin-top:1px}
.dz-dlg .dz-b{padding:4px 24px 20px 58px;font:400 14px/1.55 Barlow;color:var(--ink)}
.dz-dlg .dz-f{display:flex;justify-content:flex-end;flex-wrap:wrap;gap:8px;padding:14px 24px;border-top:1px solid var(--line)}
.btn.dz-go{background:var(--danger);border-color:var(--danger);color:#FFFFFF}
@container page (max-width:520px){.dz-dlg .dz-b{padding-left:24px}}
.empty{padding:20px 16px;color:var(--muted)}
/* ===== phone patterns (shared by all modules) ===== */
@container page (max-width:760px){
 .sl{height:auto;min-height:14px;white-space:normal;flex-wrap:wrap;row-gap:4px}
 .sl .est{line-height:1.4}
 .status{white-space:nowrap}
 .appbar{flex-wrap:nowrap;gap:8px}
 .appname{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
 .appbar .btn{flex:none}
 .row{flex-wrap:wrap}
 .row > .grow{flex:1 1 220px}
 .row.tall:has(> .status.sev){display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:12px;row-gap:6px;align-items:center}
 .row.tall:has(> .status.sev) > .status.sev{grid-column:1;grid-row:1;justify-self:start;min-width:0}
 .row.tall:has(> .status.sev) > .grow{grid-column:1 / -1;grid-row:2}
 .row.tall:has(> .status.sev) > :not(.status):not(.grow){grid-column:2;grid-row:1;justify-self:end}

 .rrow{grid-template-columns:auto auto minmax(0,1fr);row-gap:6px}
 .rrow .name{grid-column:1 / -1;white-space:normal}
 .rrow .status{min-width:0}
}

:host{display:block;height:100%}
.bp{min-height:100%;overflow-x:clip}
.appbar{min-height:calc(56px + env(safe-area-inset-top, 0px));padding-top:env(safe-area-inset-top, 0px)}
main{padding-bottom:calc(40px + env(safe-area-inset-bottom, 0px))}
/* ===== phone header ("Module header" design, as on NSPanel Companion) =====
   On a desk nothing here shows: ☰ is hidden and the save bar sits in the header as it always has. */
.save-bar{display:flex;align-items:center;gap:12px}
.bar-icon,.bar-action > svg{display:none}
@container page (max-width:760px){
 /* One line: ☰ (or ‹ on a sub-page), the name, its status and at most one icon. The actions used
    to share it, and the name was cut down to its first three letters to make room for them. The
    notch's inset goes on top of the 52px, not instead of any of it. */
 .appbar{min-height:calc(52px + env(safe-area-inset-top, 0px));padding:env(safe-area-inset-top, 0px) 8px 0;gap:4px;flex-wrap:nowrap}
 .bar-icon{display:flex;align-items:center;justify-content:center;flex:none;width:44px;height:44px;padding:0;border:0;border-radius:2px;background:transparent;color:var(--ink);cursor:pointer}
 .bar-icon:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
 .appbar .mark{margin-right:6px}
 .appname{font:700 18px/1.2 Barlow;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
 .appbar .status{padding:4px 8px;margin-left:4px}
 /* The header and the tabs stay at the top together: a bar with nothing under it reads as
    detached. 96px plus the notch, always. */
 .chrome{position:sticky;top:0;z-index:10;background:var(--canvas)}
 /* Save and Revert leave the header for the bottom of the screen, and only while there is
    something to save, something just saved or a problem to show. The page keeps room under its
    last row for the bar while it is there. */
 .save-bar{position:fixed;left:0;right:0;bottom:0;z-index:10;gap:8px;padding:10px 16px calc(10px + env(safe-area-inset-bottom, 0px));background:var(--surface);border-top:1px solid var(--line)}
 .save-bar.idle{display:none}
 .save-bar .save-state,.save-bar .save-state.ok,.save-bar button.save-state.bad{display:block;flex:1;min-width:0;max-width:none;font-size:14px;text-align:left;white-space:normal}
 .save-bar .btn{flex:none;height:44px}
 /* A class, not :has(): WebKit left the padding as it was when the bar came and went. */
 .bp.save-room main{padding-bottom:calc(88px + env(safe-area-inset-bottom, 0px))}
 /* A guide or setup: ‹ in the place of ☰, and "UNDERFLOOR HEATING" over the page's name. */
 .appbar > .back{display:none}
 .appbar .crumb{flex-direction:column;align-items:flex-start;gap:2px;min-width:0}
 .appbar .crumb a{font:600 11px/1 Barlow;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);white-space:nowrap}
 .appbar .crumb .sep{display:none}
 .appbar .crumb .appname{display:block;font:700 18px/1.15 Barlow;max-width:100%}
 /* Set up becomes an icon with its name kept for a screen reader. */
 .bar-action{width:44px;height:44px;padding:0;justify-content:center;flex:none;border:0;background:transparent;color:var(--muted)}
 .bar-action > svg{display:block}
 .bar-label{display:none}
}
`;

const PAGE_STYLES = `
/* Backup power: what the canvas draws that the kits don't, and the kits' charts in the canvas's look */
.chart{padding:16px 20px 12px}
.legend .lgk{display:inline-flex;align-items:center;gap:6px;align-self:center}
.ck.lim{--pr:84px}
.ck.lim .ck-rl{font-size:11px}
.obp .ob-col{position:absolute;bottom:0;transform:translateX(-50%);display:flex;flex-direction:column-reverse;pointer-events:none}
.obp .ob-col .p{background:var(--c-plan)}
.obp .ob-col .u{background:var(--c-off)}
.obp .ob-val{position:absolute;transform:translateX(-50%);margin:0;pointer-events:none}
.obp .ob-miss{transform:translate(-50%,50%) rotate(45deg);pointer-events:none;z-index:1}
.obp .ob-was{position:absolute;height:0;border-top:2px dashed var(--muted);transform:translateX(-50%);pointer-events:none}
.found.notfound{background:var(--wash)}
.devw .ferr{margin-top:2px}
.toolbar .pk-bar{min-width:0}
.dd.open .dd-btn{outline:2px solid var(--accent);outline-offset:1px}
.field .dd{display:block}
.field .dd-btn{width:100%;max-width:100%;overflow:hidden;text-overflow:ellipsis}
.dd-menu{max-height:280px;overflow:auto}
@container page (max-width:760px){
 /* The phone's header keeps the title and the grid pill; the queue is on the Now tab. */
 .appbar .id{display:none}
 .appbar .bar-grid{flex:none;white-space:nowrap}
 .dd-opt{white-space:normal;height:auto;min-height:36px;padding-top:9px;padding-bottom:9px;line-height:1.3}
 .chart{padding:14px 12px 10px}
 .ck.lim{--pr:62px}
 .ck.lim .ck-rl{font-size:10px}
 .obp .ob-val{font-size:10px}
 .devw .row.tall{flex-wrap:wrap}
}
/* Settings › Devices in groups, and Who is asked › Send a test question (canvas v73) */
.tq{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;padding:12px 20px;border-top:1px solid var(--line)}
.tq .hint{flex:1 1 220px;font:400 13px/1.4 Barlow,sans-serif;color:var(--muted)}
.tq-st{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;padding:10px 20px;border-top:1px solid var(--line);font:400 13px/1.45 Barlow,sans-serif;color:var(--muted)}
.tq-st.ok{background:var(--ok-wash);color:var(--ok)}
.tq-st .lnk{padding:0;border:0;background:none;color:var(--accent-ink);font:600 13px/1.4 Barlow,sans-serif;text-decoration:underline;cursor:pointer}
.tq-st .lnk:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.dg-h{padding:16px 0 8px;font:600 11px/1 Barlow,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.devw + .devw{border-top:1px solid var(--line)}
.drow{position:relative;display:grid;grid-template-columns:150px minmax(0,1fr) auto auto 28px auto;align-items:center;column-gap:12px;min-height:48px;padding:6px 20px}
.drow .dn{font:500 14px/1.3 Barlow,sans-serif;color:var(--ink)}
.drow .did{min-width:0;font:400 12px/1.3 'Roboto Mono',monospace;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.drow .dv{min-width:72px;text-align:right;font:700 15px/1.2 Barlow,sans-serif;white-space:nowrap}
.drow .dv.np{font:400 13px/1.2 Barlow,sans-serif;color:var(--muted)}
.drow .info-wrap{margin-left:0}
.drow .xb{width:28px;padding:0;justify-content:center}
.drow .slot{width:28px}
.drow .pkb{min-width:72px;justify-content:center}
.dpop{top:calc(100% - 4px);left:20px;right:20px;width:auto;max-width:none;display:flex;flex-direction:column;gap:4px}
.dpop .pl{color:var(--muted);margin-right:4px}
.dg-tog{width:100%;display:flex;align-items:center;gap:10px;min-height:48px;padding:6px 20px;background:transparent;border:0;color:var(--ink);font:400 14px/1.35 Barlow,sans-serif;text-align:left;cursor:pointer}
.dg-tog:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.dg-tog .chev{flex:none;width:14px;color:var(--muted);transition:transform .15s}
.dg-tog[aria-expanded="true"] .chev{transform:rotate(90deg)}
.dg-tog b{font-weight:600}
.dg-tog .est{color:var(--muted)}
.dd-band .devw{border-top:1px solid var(--line)}
.devw > .ferr{display:block;padding:0 20px 10px}
@container page (max-width:760px){
 .drow{grid-template-columns:minmax(0,1fr) auto auto 28px auto;row-gap:2px;padding:8px 16px}
 .drow .dn{grid-column:1;grid-row:1}
 .drow .did{grid-column:1;grid-row:2}
 .drow > :not(.dn):not(.did):not(.dpop){grid-row:1 / span 2}
 .dpop{left:16px;right:16px}
 .dg-tog{padding:8px 16px}
 .tq,.tq-st{padding-left:16px;padding-right:16px}
 .devw > .ferr{padding:0 16px 10px}
}
`;

/** The phone header's icons: stroke glyphs that take the text colour (the same as NSPanel Companion's). */
const BAR_ICONS = {
  menu: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>',
  back: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>',
  setup: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg>',
};

const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ---- Settings kit, shared by the Boiler and Underfloor heating pages -------------------------
const LOST = "Lost the connection to Home Assistant, reconnecting…";
// Home Assistant rejects in several shapes: {code, message}, {error: {code, message}}, a number.
const errText = (err) => {
  if (err == null) return "Something went wrong.";
  if (typeof err === "string") return err;
  const msg = err.message || err.error?.message || "";
  if (err === 3 || err.code === 3 || err.error?.code === 3 || /connection lost/i.test(msg)) return LOST;
  return msg || (typeof err.code === "string" ? err.code : "") || "Home Assistant refused the request.";
};
const errCode = (err) => (typeof err?.code === "string" ? err.code : typeof err?.error?.code === "string" ? err.error.code : "");
// Unsaved changes = leaves of the draft that differ from what is saved; changing one back makes it 0.
const countDiff = (a, b) => {
  if (a === b) return 0;
  const oa = a !== null && typeof a === "object", ob = b !== null && typeof b === "object";
  if (!oa || !ob) return (a ?? null) === (b ?? null) || (a != null && b != null && Number(a) === Number(b) && !isNaN(Number(a))) ? 0 : 1;
  if (Array.isArray(a) || Array.isArray(b)) return JSON.stringify(a) === JSON.stringify(b) ? 0 : 1;
  let n = 0;
  for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) n += countDiff(a[k], b[k]);
  return n;
};
const TABS = { now: "Now", history: "History", settings: "Settings" };
const tabFromHash = () => TABS[(location.hash || "").slice(1).toLowerCase()] || null;
// − / + around a number input. step, min and max are in the units shown.
const stepperHtml = (inputHtml, { min = null, max = null, value = null, err = "" } = {}) => {
  const v = value === "" || value == null ? null : Number(value);
  return `<span class="stp${err ? " err" : ""}"><button type="button" class="sb" data-sb="-1" aria-label="Less"${v != null && min != null && v <= min ? " disabled" : ""}>−</button>${inputHtml}<button type="button" class="sb" data-sb="1" aria-label="More"${v != null && max != null && v >= max ? " disabled" : ""}>+</button></span>`;
};
const ferrHtml = (err) => (err ? `<span class="ferr" role="alert">${esc(err)}</span>` : "");
const f1 = (v) => (v == null ? "—" : Number(v).toFixed(1));
const hhmm = (t) => {
  const d = new Date(t * 1000);
  return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
};
const ago = (t) => {
  if (t == null) return "never";
  const s = Math.max(0, Math.round(Date.now() / 1000 - t));
  return s < 90 ? s + " s ago" : Math.round(s / 60) + " min ago";
};
const SEV = { critical: ["status sev critical", "Critical"], warning: ["status sev waiting", "Warning"], info: ["status sev offline", "Info"] };
// Calendar days as local ISO strings ("2026-11-28"); noon avoids DST edges.
const isoOf = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const dOf = (iso) => new Date(iso + "T12:00");
const addDays = (iso, n) => { const d = dOf(iso); d.setDate(d.getDate() + n); return isoOf(d); };
const addMonths = (iso, n) => { const d = dOf(iso); d.setDate(1); d.setMonth(d.getMonth() + n); return isoOf(d); };
const monthEnd = (iso) => { const d = dOf(iso); d.setMonth(d.getMonth() + 1, 0); return isoOf(d); };
const daysIn = (a, b) => Math.round((dOf(b) - dOf(a)) / 86400000) + 1;
const MON = (iso) => dOf(iso).toLocaleDateString([], { month: "short" });
const dayMon = (iso) => `${dOf(iso).getDate()} ${MON(iso)}`;
const monthName = (iso, withYear) => dOf(iso).toLocaleDateString([], withYear ? { month: "long", year: "numeric" } : { month: "long" });
const fmtRange = (a, b) => {
  if (a === b) return dayMon(a);
  const thisYear = String(new Date().getFullYear());
  if (a.endsWith("-01") && b === monthEnd(a)) return monthName(a, !a.startsWith(thisYear));
  if (a.slice(0, 7) === b.slice(0, 7)) return `${dOf(a).getDate()} – ${dayMon(b)}`;
  return `${dayMon(a)} – ${dayMon(b)}`;
};
const minIso = (a, b) => (a < b ? a : b);
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "Thu 12 Nov" */
const dayLabel = (d) => `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
/** "Thu 27 Nov 2025": with the year when it is not this one, for the moment compared with. */
const dayLabelY = (d) => `${dayLabel(d)}${d.getFullYear() !== new Date().getFullYear() ? ` ${d.getFullYear()}` : ""}`;
/** Epoch seconds of a wall-clock moment in a time zone (Home Assistant's), not the browser's. */
const zoneFull = {};
const zonedEpoch = (y, mo, d, h, tz) => {
  const want = Date.UTC(y, mo - 1, d, h);
  try {
    const f = (zoneFull[tz || ""] ||= new Intl.DateTimeFormat("en-US", { timeZone: tz || undefined, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }));
    let t = want;
    // The zone's offset at that moment, found by asking what its clock says; twice covers a DST edge.
    for (let i = 0; i < 3; i++) {
      const p = Object.fromEntries(f.formatToParts(new Date(t)).map((x) => [x.type, x.value]));
      const wall = Date.UTC(Number(p.year), Number(p.month) - 1, Number(p.day), Number(p.hour) % 24, Number(p.minute), Number(p.second));
      if (!Number.isFinite(wall)) throw new Error("unreadable");
      if (wall === want) break;
      t += want - wall;
    }
    return t / 1000;
  } catch (_e) {
    return new Date(y, mo - 1, d, h).getTime() / 1000;
  }
};
/** Today (or another moment) as YYYY-MM-DD in a time zone. */
const isoDayIn = (d, tz) => {
  try { return new Intl.DateTimeFormat("en-CA", { timeZone: tz || undefined, year: "numeric", month: "2-digit", day: "2-digit" }).format(d); } catch (_e) { return isoOf(d); }
};
/** A YYYY-MM-DD day at an hour in a time zone, in seconds. */
const dayAt = (iso, hour, tz) => { const [y, m, d] = String(iso).split("-").map(Number); return zonedEpoch(y, m, d, hour, tz); };
const maxIso = (a, b) => (a > b ? a : b);

// Make `target`'s children look like `source`'s, touching only what differs.
// Nodes are matched by position; a focused input keeps what is being typed.
function morphChildren(target, source) {
  const a = Array.from(target.childNodes);
  const b = Array.from(source.childNodes);
  for (let i = 0; i < b.length; i++) {
    if (!a[i]) { target.appendChild(b[i].cloneNode(true)); continue; }
    morphNode(a[i], b[i]);
  }
  for (let i = a.length - 1; i >= b.length; i--) target.removeChild(a[i]);
}
function morphNode(old, fresh) {
  if (old.nodeType !== fresh.nodeType || old.nodeName !== fresh.nodeName) {
    old.replaceWith(fresh.cloneNode(true));
    return;
  }
  if (old.nodeType === Node.TEXT_NODE || old.nodeType === Node.COMMENT_NODE) {
    if (old.nodeValue !== fresh.nodeValue) old.nodeValue = fresh.nodeValue;
    return;
  }
  if (old.nodeType !== Node.ELEMENT_NODE) return;
  const focused = old === old.getRootNode().activeElement && (old.tagName === "INPUT" || old.tagName === "SELECT");
  for (const { name } of Array.from(old.attributes)) if (!fresh.hasAttribute(name)) old.removeAttribute(name);
  for (const { name, value } of Array.from(fresh.attributes)) {
    if (focused && name === "value") continue;
    if (old.getAttribute(name) !== value) old.setAttribute(name, value);
  }
  if (old.tagName === "INPUT" && !focused) {
    if (old.type === "checkbox") old.checked = fresh.hasAttribute("checked");
    else if (fresh.hasAttribute("value") && old.value !== fresh.getAttribute("value")) old.value = fresh.getAttribute("value");
  }
  if (old.tagName === "STYLE") {
    if (old.textContent !== fresh.textContent) old.textContent = fresh.textContent;
    return;
  }
  morphChildren(old, fresh);
}

const UNLOADED = "Backup power isn’t running, reconnecting…";

// ---- Backup power: words and numbers, as the canvas says them ------------------------------------
const BP = "backup_power";
// The settings that decide whether Home Assistant survives a cut nobody answers: each change is
// confirmed in a dialog before it goes into the draft, and the Save bar saves it as any other.
const DANGER = new Set(["ask_keep", "keep_answer_min", "keep_answer", "keep_after_min"]);
// The danger zone's minute fields, with their limits: confirmed once the viewer is done typing.
const DZ_MIN = { keep_answer_min: [1, 240], keep_after_min: [0, 60] };
const DZ_ICON = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"></path><path d="M12 9v4"></path><path d="M12 17h.01"></path></svg>`;
const DZ_BACK = "only the battery’s own app or buttons can turn it back on.";
/** What a danger-zone change will do. keepAfter: AC stays on when nobody answers, after the change. */
const dzWording = (key, from, to, keepAfter, mins, asking = true, after = 0) => {
  const when = after ? `once the power has been out ${after} min` : "the moment the power goes";
  if (key === "keep_after_min") {
    const lead = to ? `For the first ${to} min of an outage nothing happens: a shorter cut switches nothing. Then ` : "When the power goes, at once: ";
    return [`Change “${asking ? "Ask after" : "Act after"}” from ${from} to ${to} min?`, lead + (asking
      ? `your phones and panels are asked; if nobody answers in ${mins} min, AC ${keepAfter ? "stays on." : "goes off, and Home Assistant with it."}`
      : keepAfter ? "AC stays on and the battery runs the house." : `AC goes off, and Home Assistant with it. Then ${DZ_BACK}`), `Change to ${to} min`];
  }
  if (key === "ask_keep" && !to) {
    return ["Stop asking whether to keep AC on?", keepAfter
      ? "When the power goes nobody is asked: AC simply stays on and the battery runs the house, at night or while you’re away, until the power returns or the battery runs low."
      : `When the power goes nobody is asked: AC goes off ${when}, and Home Assistant with it. Then ${DZ_BACK}`, "Stop asking"];
  }
  if (key === "ask_keep") {
    return ["Ask again whether to keep AC on?", `When the power goes, your phones and panels are asked; if nobody answers in ${mins} min, AC ${
      keepAfter ? "stays on." : "goes off, and Home Assistant with it."}`, "Start asking"];
  }
  if (key === "keep_answer_min") {
    return [`Change “Wait for an answer” from ${from} to ${to} min?`, `When the power goes and nobody answers within ${to} min, AC ${
      keepAfter ? "stays on and the battery keeps running the house." : `goes off, and Home Assistant with it. Then ${DZ_BACK}`}${
      to < from ? " A shorter wait leaves less time to reach your phone." : ""}`, `Change to ${to} min`];
  }
  return to === "keep"
    ? ["Keep AC on if nobody answers?", "An unanswered outage keeps the battery running the house, at night or while you’re away, until the power returns or the battery runs low.", "Keep AC on"]
    : ["Turn AC off if nobody answers?", `An unanswered outage turns AC off, and Home Assistant with it. Then ${DZ_BACK}`, "Turn AC off"];
};
/** ISO time from the module → seconds. */
const T = (iso) => (iso ? Date.parse(iso) / 1000 : null);
const pad2 = (n) => String(n).padStart(2, "0");
/** Minutes as the canvas words them: "40 min", "6 h", "1 h 07 min". */
const dur = (min) => {
  const m = Math.max(0, Math.round(min));
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60), r = m % 60;
  return r ? `${h} h ${pad2(r)} min` : `${h} h`;
};
/** The canvas's tile and list figure, "3 h 38", read with "min" beside it. */
const hmin = (m) => `${Math.floor(Math.round(m) / 60)} h ${pad2(Math.round(m) % 60)}`;
const NUMWORD = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
/** "a, b and c". */
/** A draw as the tab shows it: tenths under 10 W (a controller's 0.5 W), whole watts above. */
const fmtW = (w) => (w == null ? "—" : w < 10 ? String(Math.round(w * 10) / 10) : String(Math.round(w)));
const DOTS_ICON = `<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="3" cy="8" r="1.4" fill="currentColor"/><circle cx="8" cy="8" r="1.4" fill="currentColor"/><circle cx="13" cy="8" r="1.4" fill="currentColor"/></svg>`;
const EYE_OFF_ICON = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3l18 18"/><path d="M10.6 5.1A9.8 9.8 0 0 1 12 5c5.5 0 9 7 9 7a16 16 0 0 1-2.6 3.4M6.3 6.4C3.9 8 3 12 3 12s3.5 7 9 7c1.6 0 3-.4 4.2-1.1"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>`;
const andList = (xs) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
const num = (v, dp = 0) => (typeof v === "number" && Number.isFinite(v) ? (dp ? v.toFixed(dp) : String(Math.round(v))) : "—");
/** A switch or sensor state as Settings › Devices reads it: "On", "93 %", "29 °C". */
const reading = (st) => {
  if (!st || ["unavailable", "unknown"].includes(st.state)) return "—";
  if (st.state === "on" || st.state === "off") return st.state === "on" ? "On" : "Off";
  const u = st.attributes?.unit_of_measurement;
  const n = Number(st.state);
  if (u && Number.isFinite(n)) return `${Math.round(n * 10) / 10} ${u}`;
  return String(st.state);
};
/** Plugs and sensors that only have to answer: "Reachable" says so, "On" / "Off" would not (only "unavailable" counts as gone). */
const reach = (st) => !st || st.state === "unknown" ? "—" : st.state === "unavailable" ? "Not reachable" : "Reachable";
/** Which devices only have to answer: the Reference, and a Grid plug that is not a binary_sensor (grid.py reads a binary_sensor's on / off as the grid). */
const reachOnly = (key, id) => key === "reference_entity" || (key === "grid_entity" && !String(id || "").startsWith("binary_sensor."));
/** Home Assistant's way of turning a device name into a service name. */
const slug = (s) => String(s || "").toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
// Problems: Critical, then Warning, then Info.
// What’s drawing is a tab of this page only; the settings kit holds TABS and is shared, so it is added here.
TABS.drawing = "Drawing";
const TAB_NAMES = { Drawing: "What’s drawing" };
const SEVR = { critical: 0, warning: 1, info: 2 };
const KIND_PILL = { planned: ["Planned", "status waiting"], unplanned: ["Unplanned", "status critical"], no_cut: ["Didn’t come", "status offline"], removed: ["Taken off", "status offline"] };
// Settings › Devices as canvas v73 groups them: Power line, Battery, and Battery details (folded).
// [setting, name, Pick:, Why:, optional]. Pick and Why are the canvas's ⓘ texts; the numbers in them
// that are settings (100 V, 80 %, 0 °C) are read from the settings when shown.
const DEVICE_GROUPS = [
  ["Power line", [
    ["grid_entity", "Grid plug", "A plug on the grid-only line, not powered by the battery.", "When it stops answering, the power is out.", false],
    ["grid_voltage_entity", "Grid voltage", "That plug’s voltage reading.", "Under 100 V counts as no power, even if the plug still answers.", true],
    ["reference_entity", "Reference", "Any Zigbee device powered by the battery.", "It only has to answer Home Assistant; whether it is on or off doesn’t matter. Grid plug gone but this one answers: a power cut. Both gone: Zigbee is down, not the power.", true],
  ]],
  ["Battery", [
    ["ac_entity", "AC output", "The switch for the battery’s AC sockets.", "Everything on the reserve line runs from them.", false],
    ["level_entity", "Level", "Battery charge in %.", "Decides when to charge and how long the battery lasts.", false],
    ["charger_entity", "Charger plug", "The plug that charges the battery from the grid. It can be the same plug as Grid plug.", "Set its power-on behaviour to Off, so it doesn’t start charging by itself when the power comes back.", false],
  ]],
];
const DEVICE_DETAILS = [
  ["ac_timeout_entity", "AC timeout", "The battery’s own “AC timeout” setting.", "The battery switches AC off by itself after this long with little load. Anything but Never can cut the house off in the middle of an outage, so the page warns about it. Change it in the battery’s app — this page only reads it.", true],
  ["connection_entity", "Connection", "The battery’s online / status sensor.", "Tells whether Home Assistant can reach the battery. If it can’t, AC can’t be switched, so the page warns — urgently during an outage.", true],
  ["reconnect_entity", "Cloud reconnect", "The battery integration’s Reconnect button. Left empty, the one on the AC switch’s device is used.", "Pressed when a reading is in doubt, so the battery’s cloud sends every reading again — it can show AC on or off wrongly for half an hour.", true],
  ["battery_temp_entity", "Battery temperature", "The battery pack’s temperature.", "Warns when it’s too hot, or too cold to charge (below 0 °C).", true],
  ["inverter_temp_entity", "Inverter temperature", "The temperature of the battery’s AC inverter.", "Shown on Now while the battery runs the house.", true],
  ["health_entity", "Health", "The battery’s state of health in %.", "Warns below 80 %. Time left allows for it.", true],
  ["cycles_entity", "Charge cycles", "The battery’s cycle counter.", "Shown next to health.", true],
  ["power_out_entity", "Output power", "What the battery gives out, in watts.", "What the house draws from the battery. Used for “time left”.", true],
  ["power_in_entity", "Input power", "What the battery takes in, in watts.", "Charging power. Used to count the energy charged and to spot a charger that’s on but not charging.", true],
  ["time_to_full_entity", "Time to full", "The battery’s own estimate of time to full.", "Shown while charging.", true],
  ["time_left_entity", "Time left", "The battery’s own estimate of time left.", "Used for “time left” and the “won’t last the outage” warning. Without it the page works it out from level and output power.", true],
  ["max_charge_entity", "Max charge level", "The battery’s own charge limit setting.", "Charging stops at the lower of this and Stop charging at. This page only reads it.", true],
  ["min_discharge_entity", "Min discharge level", "The battery’s own discharge limit setting.", "Time left counts down to this level. This page only reads it.", true],
];
const DEVICES = [...DEVICE_GROUPS.flatMap(([, rows]) => rows), ...DEVICE_DETAILS];
const DETAIL_KEYS = new Set(DEVICE_DETAILS.map(([key]) => key));
const DET_KEY = "backup_power.devices.details";  // the viewer's open / folded Battery details
const TQ_ANSWER = { keep: "Keep on", off: "Turn off" };
// Each setting as Settings names it, for "Check <label>" when the module refuses a save.
const FIELD_LABELS = {
  use_schedule: "Use the outage schedule", city: "Town or village", street: "Street", house: "House", refresh_min: "Check the schedule every",
  lead_min: "Turn the battery’s AC on", ask_keep: "Ask whether to keep the battery’s AC on", keep_answer_min: "Wait for an answer (power out)",
  keep_answer: "If nobody answers (power out)", off_wait_min: "Ask to turn AC off after", off_answer_min: "Wait for an answer (outage didn’t come)",
  off_answer: "If nobody answers (outage didn’t come)", phones: "Phones", ask_ha: "Home Assistant", ask_panels: "Panels",
  manage_charging: "Charge the battery through the charger outlet", charge_start_below: "Start charging below", charge_stop_at: "Stop charging at",
  flaresolverr_url: "FlareSolverr address", back_ask: "Ask whether to turn the battery’s AC off", back_answer_min: "Wait for an answer (power back)",
  back_answer: "If nobody answers (power back)", keep_after_min: "Ask or act after (power out)", back_after_min: "Ask or act after (power back)",
  off_ask: "Ask whether to turn AC off (outage didn’t come)", charge_wait_ac: "Start only once the battery’s AC is off", charge_ac_kept: "If AC is kept on", steady_grid_min: "After an outage, wait for a steady grid", topup_hours: "Top up before a planned outage",
  near_checks: "Check more often near a planned outage", near_removed_every_min: "Taken off near its start: check every",
  timer_reset: "Restart the battery’s AC timer while waiting", timer_reset_min: "Switch AC off and on again every",
  cloud_recheck: "Ask the battery’s cloud again when in doubt", doubt_min: "Trust AC reading off by itself after",
  draws: "What’s drawing › Devices: a device’s draw", model_draws: "What’s drawing › Devices: a model’s draw",
  hidden: "What’s drawing › Hidden", manual_devices: "What’s drawing › On plain sockets",
};
for (const [key, name] of DEVICES) FIELD_LABELS[key] = name;
const SNIP = "trigger:\n  - trigger: event\n    event_type: backup_power_restored\ncondition:\n  - \"{{ trigger.event.data.minutes_out > 30 }}\"\naction:\n  - action: hassio.addon_restart\n    data: { addon: core_zigbee2mqtt }";

// =================================================================================================
// Chart kit — one chart that behaves as the Boiler History chart does: ‹ − + › to move and zoom,
// drag (and pinch) to move, Ctrl/⌘ + wheel to zoom, double-click to show everything, tap a column
// to read every visible series (with "was" values when comparing), a crosshair, and legend chips
// that switch series on and off. Self-contained, so it can be copied whole into the Boiler and
// Underfloor heating pages: add CK_STYLES to the page's styles, make one `new ChartKit({ render })`,
// send it the stack's pointer, wheel and dblclick events and every click whose data-act starts
// with "ck-". A chart is drawn with `kit.html(key, config)`; what it shows (zoom, the moment being
// read, hidden series) is kept per key in the kit, so a live update redraws without losing it.
// =================================================================================================
const CK_STYLES = `
.ck{--pl:34px;--pr:0px;position:relative}
.ck.dual{--pr:40px}
.ck-top{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;margin-bottom:10px}
.ck-top > .small{flex:1 1 260px;min-width:0}
.ck-ctl{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.seg.zoom button{min-width:36px;font-size:16px;padding:0 10px}
.seg.zoom button:disabled{color:var(--disabled);cursor:default}
.bc-read{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px;min-height:40px;padding:8px 12px;background:var(--canvas);border:1px solid var(--line);margin-bottom:14px;font:400 13px/1.3 Barlow}
.bc-t{font:500 13px/1 'Roboto Mono',monospace;color:var(--ink)}
.bc-v{display:inline-flex;align-items:center;gap:6px;color:var(--muted);white-space:nowrap}
.bc-v b{color:var(--ink);font-weight:600;font-variant-numeric:tabular-nums}
.bc-v .was{font-size:12px}
.bc-v.wrap{white-space:normal;display:inline}
.ck-stack{position:relative;touch-action:pan-y;cursor:grab;-webkit-user-select:none;user-select:none}
.ck-stack.dragging{cursor:grabbing}
.ck-pt{font:600 12px/1.3 Barlow;color:var(--muted);margin:14px 0 6px var(--pl)}
.ck-pt:first-child{margin-top:0}
.ck-pt .small{font-weight:400}
.ck-p{position:relative;margin:0 var(--pr) 0 var(--pl)}
.ck-p svg{position:absolute;inset:0;width:100%;height:100%;overflow:hidden}
.ck-y{position:absolute;left:calc(-1 * var(--pl));width:calc(var(--pl) - 6px);text-align:right;font:400 11px/1 Barlow;color:var(--muted);transform:translateY(-50%);white-space:nowrap}
.ck-y.r{left:auto;right:calc(-1 * var(--pr));width:calc(var(--pr) - 6px);text-align:left}
.ck-rl{position:absolute;left:calc(100% + 6px);transform:translateY(-50%);font:600 12px/1 Barlow;white-space:nowrap}
.ck-empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;font:400 13px/1.45 Barlow;color:var(--muted)}
.ck-lanes{display:flex;flex-direction:column;gap:6px;margin:12px var(--pr) 0 0}
.ck-lane{display:grid;grid-template-columns:var(--pl) minmax(0,1fr);align-items:center}
.ck-lane .ln{font:600 10px/1 Barlow;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);overflow:hidden;white-space:nowrap}
.ck-lane svg{display:block;width:100%;height:12px;background:var(--raised)}
.cx{position:absolute;top:0;bottom:0;width:0;border-left:1px dashed var(--ink);opacity:.6;pointer-events:none;z-index:2}
.csnap{position:absolute;top:0;bottom:0;left:var(--pl);right:var(--pr);display:flex;z-index:3}
.csnap button{flex:1;min-width:0;border:0;background:transparent;padding:0;cursor:crosshair}
.csnap button:hover{background:rgba(127,127,127,.08)}
.csnap button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.ck-xax{position:relative;height:14px;margin:8px var(--pr) 0 var(--pl);font:400 11px/1 Barlow;color:var(--muted)}
.ck-xax span{position:absolute;top:0;white-space:nowrap}
.lg{display:inline-flex;align-items:center;gap:6px;background:none;border:1px solid var(--line);border-radius:2px;padding:4px 8px;color:var(--muted);font:400 12px/1 Barlow;cursor:pointer}
.lg.off{opacity:.55;text-decoration:line-through}
.lg:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.lg-hint{align-self:center}
.charthint{color:var(--muted);font:400 12px/1.4 Barlow;margin-left:auto;align-self:center}
.sw.dash{background:none;border-top:2px dashed var(--c-set);height:0}
.sw.odash{background:none;border-top:2px dashed var(--c-out);height:0}
.sw.fdash{background:none;border-top:2px dashed var(--c-floor);height:0}
@container page (max-width:760px){
 .charthint{margin-left:0;flex-basis:100%}
 .ck-xax span.alt{display:none}
 .ck.slim{--pr:0px}
 .ck.slim .ck-rl{display:none}
}
`;

class ChartKit {
  /** host: { render() } — the page redraws itself; the kit only keeps what each chart shows. */
  constructor(host) {
    this.host = host;
    this.st = {};
    this.cfg = {};
    this.g = null;
    this.moved = false;
    this.dragEnd = 0;
  }

  static esc(v) {
    return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  /** What one chart shows: span and offset from the end (seconds), the moment read, hidden series. */
  state(key) {
    return (this.st[key] ||= { span: null, off: 0, at: null, hidden: new Set() });
  }

  /** A new range: show all of it and read the default moment again. Hidden series stay hidden. */
  reset(key) {
    const s = this.state(key);
    Object.assign(s, { span: null, off: 0, at: null });
  }

  _clamp(key) {
    const s = this.state(key), c = this.cfg[key];
    if (!c) return s;
    const full = Math.max(1, c.end - c.start);
    const min = Math.min(c.min || full, full);
    let span = s.span == null ? full : Math.min(Math.max(s.span, min), full);
    if (c.unit) span = Math.min(full, Math.max(c.unit, Math.round(span / c.unit) * c.unit));
    s.span = span >= full ? null : span;
    let off = Math.min(Math.max(s.off, 0), full - span);
    if (c.unit) off = Math.round(off / c.unit) * c.unit;
    s.off = Math.min(Math.max(off, 0), full - span);
    return s;
  }

  /** The window being shown: t0…t1 and x(t) across a 1000-wide plot. */
  win(key) {
    const c = this.cfg[key];
    const s = this._clamp(key);
    const full = Math.max(1, c.end - c.start);
    const span = s.span == null ? full : s.span;
    const t1 = c.end - s.off, t0 = t1 - span;
    return { t0, t1, span, full, off: s.off, hidden: s.hidden,
      x: (t) => ((t - t0) / span) * 1000, f: (t) => (t - t0) / span,
      atStart: s.off >= full - span - 0.5, atEnd: s.off <= 0.5 };
  }

  // ---- clicks: ck-nav (key:how), ck-pick (key:t), ck-series (key:id), ck-reset (key) ----------

  click(act, v) {
    const i = v.indexOf(":");
    const key = i < 0 ? v : v.slice(0, i), arg = i < 0 ? "" : v.slice(i + 1);
    if (!this.cfg[key]) return;
    const s = this.state(key);
    if (act === "ck-pick") {
      // A drag ends on a column; that is not a tap.
      if (Date.now() - this.dragEnd < 400) return;
      s.at = Number(arg);
    } else if (act === "ck-series") {
      s.hidden.has(arg) ? s.hidden.delete(arg) : s.hidden.add(arg);
    } else if (act === "ck-reset") {
      this.reset(key);
    } else if (act === "ck-nav") {
      const w = this.win(key);
      if (arg === "back") s.off = w.off + w.span / 2;
      else if (arg === "fwd") s.off = w.off - w.span / 2;
      else {
        const span = arg === "in" ? w.span / 2 : w.span * 2;
        // Zoom about the moment being read; with none, the right edge stays put.
        const mid = s.at != null && s.at >= w.t0 && s.at <= w.t1 ? s.at : null;
        s.span = span;
        s.off = mid == null ? w.off : this.cfg[key].end - (mid + span / 2);
      }
    }
    this._clamp(key);
    this.host.render();
  }

  // ---- gestures --------------------------------------------------------------------------------

  down(e) {
    const stack = e.target.closest?.("[data-ck]");
    if (!stack || !this.cfg[stack.dataset.ck]) return;
    const key = stack.dataset.ck;
    // A first finger starts a new gesture. A finger whose lift never reached the page (the element
    // under it redrawn mid-drag) must not linger and turn this tap into a pinch.
    if (!this.g || this.g.key !== key || e.isPrimary) this.g = { key, pointers: new Map() };
    const g = this.g;
    g.stack = stack;
    g.pointers.set(e.pointerId, { x: e.clientX, x0: e.clientX });
    for (const p of g.pointers.values()) p.x0 = p.x;
    const w = this.win(key);
    g.start = { span: w.span, off: w.off, width: stack.getBoundingClientRect().width || 1 };
    if (g.pointers.size === 2) { const [p, q] = [...g.pointers.values()]; g.pinch0 = Math.abs(p.x - q.x) || 1; }
    this.moved = false;
  }

  move(e) {
    const g = this.g;
    if (!g || !g.pointers.has(e.pointerId)) return;
    g.pointers.get(e.pointerId).x = e.clientX;
    const s = this.state(g.key);
    if (g.pointers.size === 1) {
      const dx = e.clientX - g.pointers.get(e.pointerId).x0;
      if (Math.abs(dx) < 6 && !this.moved) return;
      // Hold the finger only once it drags: held from the start, a plain click lands on the
      // chart instead of the moment under it, and the read-out never moves.
      if (!g.drag) { try { g.stack.setPointerCapture(e.pointerId); } catch (_) { /* not every browser allows it */ } }
      this.moved = true;
      g.drag = true;
      s.span = g.start.span;
      s.off = g.start.off + (dx / g.start.width) * g.start.span; // drag right = back in time
    } else if (g.pointers.size === 2 && g.pinch0) {
      const [p, q] = [...g.pointers.values()];
      this.moved = true;
      g.drag = true;
      s.span = g.start.span * (g.pinch0 / (Math.abs(p.x - q.x) || 1));
    }
    this._clamp(g.key);
    this._frame ||= requestAnimationFrame(() => { this._frame = null; this.host.render(); });
  }

  up(e) {
    const g = this.g;
    if (!g) return;
    g.pointers.delete(e.pointerId);
    if (!g.pointers.size) {
      const was = g.drag;
      this.g = null;
      if (was) { this.dragEnd = Date.now(); this.moved = false; this.host.render(); }
    }
  }

  wheel(e) {
    const stack = e.target.closest?.("[data-ck]");
    if (!stack || !this.cfg[stack.dataset.ck] || !(e.ctrlKey || e.metaKey)) return; // plain scrolling scrolls the page
    e.preventDefault();
    const w = this.win(stack.dataset.ck);
    this.state(stack.dataset.ck).span = w.span * (e.deltaY > 0 ? 1.25 : 1 / 1.25);
    this._clamp(stack.dataset.ck);
    this.host.render();
  }

  dbl(e) {
    const stack = e.target.closest?.("[data-ck]");
    if (!stack || !this.cfg[stack.dataset.ck]) return;
    this.reset(stack.dataset.ck);
    this.host.render();
  }

  // ---- helpers for the charts' own drawing -----------------------------------------------------

  /** Evenly spaced values over start…end as [t, v] at each bucket's middle. */
  static buckets(values, start, end) {
    const n = (values || []).length;
    const step = (end - start) / Math.max(1, n);
    return (values || []).map((v, i) => [start + (i + 0.5) * step, typeof v === "number" && Number.isFinite(v) ? v : null]);
  }

  /** The point nearest t, within `within` seconds; null when there is none or it has no value. */
  static at(points, t, within = Infinity) {
    if (!points || !points.length) return null;
    let lo = 0, hi = points.length - 1;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (points[mid][0] < t) lo = mid + 1; else hi = mid; }
    const cand = [points[lo], points[lo - 1]].filter(Boolean).sort((a, b) => Math.abs(a[0] - t) - Math.abs(b[0] - t))[0];
    return cand && Math.abs(cand[0] - t) <= within ? cand : null;
  }

  /** Path data for the points inside the window (one either side), broken where nothing was recorded. */
  static path(points, w, y) {
    const out = [];
    let open = false;
    const n = (points || []).length;
    for (let i = 0; i < n; i++) {
      const [t, v] = points[i];
      const next = points[i + 1], prev = points[i - 1];
      if (t < w.t0 && !(next && next[0] >= w.t0)) continue;
      if (t > w.t1 && !(prev && prev[0] <= w.t1)) continue;
      if (v === null || v === undefined) { open = false; continue; }
      out.push(`${open ? "L" : "M"}${w.x(t).toFixed(1)} ${y(v).toFixed(1)}`);
      open = true;
    }
    return out.join(" ");
  }

  /** Values of the points inside the window. */
  static seen(points, w) {
    return (points || []).filter(([t, v]) => t >= w.t0 && t <= w.t1 && typeof v === "number").map(([, v]) => v);
  }

  /** Spans [a, b] as rects across the plot. */
  static spans(spans, w, height, fill) {
    return (spans || []).filter(([a, b]) => b > w.t0 && a < w.t1).map(([a, b]) => {
      const x0 = Math.max(0, w.x(a)), x1 = Math.min(1000, w.x(b));
      return `<rect x="${x0.toFixed(1)}" y="0" width="${Math.max(1, x1 - x0).toFixed(1)}" height="${height}" fill="${fill}"></rect>`;
    }).join("");
  }

  /** A tick ladder: lo…hi in `step`s, with y(v) for a plot `height` high. */
  static scale(lo, hi, height, step) {
    const y = (v) => height - ((v - lo) / Math.max(1e-9, hi - lo)) * height;
    const ticks = [];
    for (let v = hi; v >= lo - 1e-9; v -= step) ticks.push({ v: Math.round(v * 100) / 100, y: y(v), top: `${((y(v) / height) * 100).toFixed(2)}%` });
    return { lo, hi, y, ticks };
  }

  static grid(ticks, extra = "") {
    return ticks.map((t) => `<line x1="0" x2="1000" y1="${t.y.toFixed(1)}" y2="${t.y.toFixed(1)}" stroke="var(--line)" stroke-width="1" vector-effect="non-scaling-stroke"${extra}></line>`).join("");
  }

  static ylabs(ticks, fmt, right = false) {
    return ticks.map((t) => `<div class="ck-y${right ? " r" : ""}" style="top:${t.top}">${ChartKit.esc(fmt(t.v))}</div>`).join("");
  }

  static two(n) { return String(n).padStart(2, "0"); }

  /** Clock-aligned time labels for the window, as the Underfloor heating page's _clockAxis. */
  static axis(w, { now = null } = {}) {
    const D = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], M = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const hours = w.span / 3600;
    const marks = [];
    const d = new Date(w.t0 * 1000);
    const hm = (x) => `${ChartKit.two(x.getHours())}:${ChartKit.two(x.getMinutes())}`;
    if (hours <= 80) {
      const every = hours <= 3 ? 0.5 : hours <= 8 ? 1 : hours <= 30 ? 3 : 12;
      d.setMinutes(0, 0, 0);
      for (let t = d.getTime() / 1000; t <= w.t1; t += 1800) {
        const x = new Date(t * 1000), h = x.getHours() + x.getMinutes() / 60;
        if (t < w.t0 || Math.abs(h / every - Math.round(h / every)) > 1e-6) continue;
        marks.push([t, every >= 12 ? `${D[x.getDay()]} ${hm(x)}` : hm(x)]);
      }
    } else {
      const days = w.span / 86400;
      const every = days <= 10 ? 1 : days <= 20 ? 2 : days <= 45 ? 5 : days <= 100 ? 14 : 30;
      d.setHours(12, 0, 0, 0);
      const marksAll = [];
      for (; d.getTime() / 1000 <= w.t1; d.setDate(d.getDate() + 1)) if (d.getTime() / 1000 >= w.t0) marksAll.push(new Date(d));
      // Counted back from the latest day, so the newest day is always labelled.
      marksAll.reverse().forEach((x, k) => { if (k % every === 0) marks.push([x.getTime() / 1000, days <= 10 ? `${D[x.getDay()]} ${x.getDate()}` : `${x.getDate()} ${M[x.getMonth()]}`]); });
      marks.reverse();
    }
    const out = [];
    let k = 0;
    if (now != null && now >= w.t0 && now <= w.t1) out.push(`<span style="left:${(w.f(now) * 100).toFixed(2)}%;transform:${w.f(now) < 0.02 ? "none" : "translateX(-50%)"}">now</span>`);
    for (const [t, label] of marks) {
      const p = w.f(t) * 100;
      if (now != null && Math.abs(p - w.f(now) * 100) < 9) continue;
      const tr = p < 2 ? "none" : p > 98 ? "translateX(-100%)" : "translateX(-50%)";
      out.push(`<span${k++ % 2 ? ' class="alt"' : ""} style="left:${p.toFixed(2)}%;transform:${tr}">${ChartKit.esc(label)}</span>`);
    }
    return out.join("");
  }

  // ---- the chart -------------------------------------------------------------------------------

  /**
   * config:
   *   start, end      the whole range (seconds); min: the shortest window; unit: snap the window to whole units
   *   summary(w)      the line above the chart
   *   controls        extra html beside ‹ − + › (range presets, dates)
   *   readout(t, w)   → { t, time, vals: [{k, v, was, swc, sw}], tail } for the moment t
   *   defaultAt       "end" (latest, the default) or "start" (now, for a forecast); latest: the word after it
   *   panels(w)       the plots, lanes and labels inside the stack (w.at is the moment read)
   *   snaps(w)        the moments the tap columns read (default 48 even columns)
   *   axis(w)         the time labels (default ChartKit.axis)
   *   legend          [{id, label, swc, sw}] chips; extras: html after them; hint: the words at the end
   *   cls             "dual" for a right-hand axis, "slim" to drop the right gutter on a phone
   */
  html(key, c) {
    this.cfg[key] = { start: c.start, end: c.end, min: c.min, unit: c.unit };
    const s = this.state(key);
    const w = this.win(key);
    const E = ChartKit.esc;
    const atRaw = s.at != null && s.at >= w.t0 && s.at <= w.t1 ? s.at : null;
    const fallback = c.defaultAt === "start" ? w.t0 : w.t1;
    const rd = c.readout(atRaw ?? fallback, w) || { t: atRaw ?? fallback, time: "", vals: [] };
    const edge = c.defaultAt === "start" ? w.atStart : w.atEnd;
    w.at = rd.t;
    const nav = `<div class="seg zoom" role="group" aria-label="Move and zoom the chart">
      <button type="button" data-act="ck-nav" data-v="${E(key)}:back" aria-label="Earlier"${w.atStart ? " disabled" : ""}>‹</button><button type="button" data-act="ck-nav" data-v="${E(key)}:out" aria-label="Zoom out"${w.span >= w.full ? " disabled" : ""}>−</button><button type="button" data-act="ck-nav" data-v="${E(key)}:in" aria-label="Zoom in"${w.span <= Math.min(c.min || w.full, w.full) + 1 ? " disabled" : ""}>+</button><button type="button" data-act="ck-nav" data-v="${E(key)}:fwd" aria-label="Later"${w.atEnd ? " disabled" : ""}>›</button></div>`;
    const read = `<div class="bc-read" aria-live="polite"><span class="bc-t">${E(rd.time)}${atRaw == null && edge && c.latest ? E(c.latest) : ""}</span>${
      rd.vals.map((v) => `<span class="bc-v">${v.swc ? `<i class="${E(v.swc)}" style="${E(v.sw || "")}"></i>` : ""}${E(v.k)} <b>${E(v.v)}</b>${v.was != null ? `<span class="was">was ${E(v.was)}</span>` : ""}</span>`).join("")}${
      rd.tail ? `<span class="bc-v small wrap">${E(rd.tail)}</span>` : ""}</div>`;
    const snaps = c.snaps ? c.snaps(w) : Array.from({ length: 48 }, (_, k) => w.t0 + ((k + 0.5) * w.span) / 48);
    const label = c.snapLabel || ((t) => new Date(t * 1000).toLocaleString());
    const cross = rd.t >= w.t0 && rd.t <= w.t1 ? `<div class="cx" style="left:calc(var(--pl) + (100% - var(--pl) - var(--pr)) * ${w.f(rd.t).toFixed(4)})"></div>` : "";
    const dragging = this.g && this.g.key === key && this.g.drag;
    const changed = w.span < w.full || w.off > 0.5;
    const chips = (c.legend || []).map((g) => {
      const off = s.hidden.has(g.id);
      return `<button type="button" class="lg${off ? " off" : ""}" aria-pressed="${!off}" data-act="ck-series" data-v="${E(key)}:${E(g.id)}"><i class="${E(g.swc)}" style="${E(off ? "" : g.sw || "")}"></i>${E(g.label)}</button>`;
    }).join("");
    const hint = changed ? `<button type="button" class="btn sm quiet" data-act="ck-reset" data-v="${E(key)}">${E(c.resetWord || "Show the whole range")}</button>`
      : E(`${c.hint || "Tap the chart to read it"} · ‹ › to move, − + to zoom · or drag the chart`);
    return `<div class="chart"><div class="ck${c.cls ? ` ${c.cls}` : ""}">
      <div class="ck-top"><span class="small">${E(c.summary ? c.summary(w) : "")}</span><div class="ck-ctl">${nav}${c.controls || ""}</div></div>
      ${read}
      <div class="ck-stack${dragging ? " dragging" : ""}" data-ck="${E(key)}">
        ${c.panels(w)}
        ${cross}
        <div class="csnap">${snaps.map((t) => `<button type="button" data-act="ck-pick" data-v="${E(key)}:${Math.round(t)}" aria-label="Read ${E(label(t))}"></button>`).join("")}</div>
      </div>
      <div class="ck-xax">${c.axis ? c.axis(w) : ChartKit.axis(w)}</div>${c.after || ""}
    </div></div>
    <div class="legend"><span class="small lg-hint">Show:</span>${chips}${c.extras || ""}<span class="charthint">${hint}</span></div>`;
  }
}
// ===================================================== end of the Chart kit ======================


// =================================================================================================
// Period picker kit — the one period picker every chart page uses, as the Boiler's History had it:
// ‹ › step the period, the period button opens presets beside a two-month calendar (one month, as a
// sheet from the bottom, on a phone), and "vs" opens what to compare with. Self-contained, so it is
// copied whole between the Boiler, Room Thermostat and Underfloor heating pages: add PK_STYLES to the
// page's styles, make one `new PeriodKit({ render, tz })`, send it every click whose data-act starts
// with "pp-" and call `kit.place(root)` after each render. A picker is drawn with `kit.bar(key, cfg)`
// and read with `kit.sel(key, cfg)`; what it holds (the period, the comparison, an open panel and its
// draft) is kept per key in the kit, so a redraw keeps it. Days are Home Assistant's (tz()).
// cfg:
//   presets   the periods offered, in order: h6 h24 d3 (rolling up to now), today yesterday last7
//             last30 last90 month lastmonth since, custom (the calendar)
//   initial   the preset a fresh picker shows
//   compare   the comparisons offered, in order: previous before_module lastyear custom none; [] = none
//   first     the earliest day that can be picked (YYYY-MM-DD), or null
//   maxDays   the longest period in days, or null
//   since     the first day of "Since this module", or null (the preset is then off)
//   before    [first, last] days of "Before this module", or null (the comparison is then off)
//   yearDays  last year as this many days back (364 keeps the weekday); default the same date
//   note      (draft, isCompare) => words added to the panel's footer, or null
//   onChange  (sel) => …, after a period or a comparison is applied or stepped
// sel: { preset, label, rolling, hours (rolling) | null, days [first, last] | null, start, end (seconds),
//   cmp: { kind: previous | lastyear | before_module | custom | none, label, days [first, last] | null,
//   shiftDays (custom on hours: the same hours that many days before) | null, start, end (seconds) | null } }
// =================================================================================================
const PK_STYLES = `
.pk-bar{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
.pk-group{position:relative;display:inline-flex;gap:4px;align-items:center;min-width:0}
.pk-vs{font:400 13px/1.45 Barlow,sans-serif;color:var(--muted)}
.pk-nav{height:28px;width:36px;padding:0;display:inline-flex;align-items:center;justify-content:center;border:1px solid var(--line);border-radius:2px;background:var(--raised);color:var(--ink);font:600 16px/1 Barlow,sans-serif;cursor:pointer;white-space:nowrap}
.pk-nav:disabled{color:var(--disabled);opacity:.45;cursor:default}
.pk-btn{height:36px;min-width:0;padding:0 32px 0 12px;background:var(--canvas);border:1px solid var(--line);border-radius:2px;font:600 14px/1 Barlow,sans-serif;color:var(--ink);position:relative;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer;text-align:left}
.pk-btn::after{content:'▾';position:absolute;right:12px;top:50%;transform:translateY(-50%);color:var(--muted)}
.pk-nav:focus-visible,.pk-btn:focus-visible,.pk-act:focus-visible,.pk-presets button:focus-visible,.pk-grid button:focus-visible,.pk-mh button:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.pk-scrim{position:fixed;inset:0;z-index:29}
.pk-panel{position:absolute;top:calc(100% + 8px);left:0;z-index:30;display:grid;width:max-content;grid-template-columns:220px auto;background:var(--surface);border:1px solid var(--line);box-shadow:0 8px 24px rgba(0,0,0,.35);max-width:calc(100vw - 32px);text-align:left}
.pk-presets{display:flex;flex-direction:column;padding:8px;border-right:1px solid var(--line);gap:2px}
.pk-title{font:600 11px/1 Barlow,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);padding:8px 10px 6px}
.pk-presets button{display:flex;flex-direction:column;align-items:flex-start;gap:2px;text-align:left;padding:8px 10px;border:0;border-radius:2px;background:none;color:var(--ink);font:400 14px/1.2 Barlow,sans-serif;cursor:pointer}
.pk-presets button .meta{font-size:12px;color:var(--muted)}
.pk-presets button.on{background:var(--wash);box-shadow:inset 3px 0 0 var(--accent)}
.pk-presets button:disabled{color:var(--disabled);cursor:default}
.pk-presets button:disabled .meta{color:var(--disabled)}
.pk-cals{display:flex;flex-direction:column;min-width:0}
.pk-months{display:flex;gap:24px;padding:16px 20px}
.pk-mh{display:flex;align-items:center;justify-content:space-between;gap:8px;font:600 14px/1 Barlow,sans-serif;color:var(--ink);margin-bottom:12px;min-height:28px}
.pk-mh button{width:28px;height:28px;border:0;background:none;color:var(--ink);font-size:16px;cursor:pointer;border-radius:2px}
.pk-mh button:disabled{visibility:hidden}
.pk-month.second .pk-mh button[data-v$="|-1"]{visibility:hidden}
.pk-grid{display:grid;grid-template-columns:repeat(7,36px);gap:2px}
.pk-grid .dow{font:600 11px/1 Barlow,sans-serif;color:var(--muted);text-align:center;padding:6px 0}
.pk-grid button{height:36px;border:0;background:none;color:var(--ink);font:400 14px/1 Barlow,sans-serif;cursor:pointer;border-radius:2px;font-variant-numeric:tabular-nums}
.pk-grid button.in{background:var(--wash)}
.pk-grid button.end{background:var(--accent);color:var(--on-accent);font-weight:700}
.pk-grid button.today{box-shadow:inset 0 0 0 1px var(--line)}
.pk-grid button:disabled{color:var(--disabled);cursor:default}
.pk-grid .blank{visibility:hidden}
.pk-foot{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:12px 20px;border-top:1px solid var(--line)}
.pk-foot .pk-sel{min-width:0;flex:1 1 180px;font:400 13px/1.45 Barlow,sans-serif;color:var(--muted)}
.pk-act{height:28px;padding:0 12px;display:inline-flex;align-items:center;border:1px solid var(--line);border-radius:2px;background:var(--raised);color:var(--ink);font:600 13px/1 Barlow,sans-serif;cursor:pointer;white-space:nowrap}
.pk-act.quiet{background:transparent;border-color:transparent;color:var(--muted)}
.pk-act.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent)}
.pk-act:disabled{opacity:.45;cursor:default}
@container page (max-width:760px){
 .pk-panel{position:fixed;left:0;right:0;top:auto;bottom:0;width:auto;max-width:none;max-height:88vh;overflow:auto;grid-template-columns:1fr;border-radius:12px 12px 0 0;padding-bottom:env(safe-area-inset-bottom, 0px)}
 .pk-presets{flex-direction:row;flex-wrap:wrap;border-right:0;border-bottom:1px solid var(--line);gap:6px}
 .pk-title{width:100%}
 .pk-presets button{border:1px solid var(--line);padding:8px 12px}
 .pk-presets button .meta{display:none}
 .pk-months{justify-content:center;padding:16px}
 .pk-month.first{display:none}
 .pk-month.second .pk-mh button[data-v$="|-1"]:not(:disabled){visibility:visible}
 .pk-scrim{background:rgba(0,0,0,.5)}
 .pk-month{flex:1;max-width:420px}
 .pk-grid{grid-template-columns:repeat(7,minmax(36px,1fr))}
 .pk-foot{padding:12px 16px}
}
`;

class PeriodKit {
  /** host: { render(), tz() } — the page redraws itself and knows Home Assistant's time zone. */
  constructor(host) {
    this.host = host;
    this.st = {};
    this.cfg = {};
    this.open = null; // { key, which: "range" | "cmp", draft }
  }

  static PRESETS = {
    h6: ["Last 6 h", 6], h24: ["Last 24 h", 24], d3: ["Last 3 days", 72],
    today: ["Today"], yesterday: ["Yesterday"], last7: ["Last 7 days"], last30: ["Last 30 days"], last90: ["Last 90 days"],
    month: ["This month"], lastmonth: ["Last month"], since: ["Since this module"], custom: ["Custom range"],
  };

  static COMPARE = { previous: "Previous period", before_module: "Before this module ≈", lastyear: "Same period last year", custom: "Custom range", none: "Nothing" };

  static esc(v) {
    return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // ---- days as YYYY-MM-DD; noon keeps a day clear of DST edges -----------------------------------

  static dOf(iso) { return new Date(iso + "T12:00"); }
  static isoOf(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
  static addDays(iso, n) { const d = PeriodKit.dOf(iso); d.setDate(d.getDate() + n); return PeriodKit.isoOf(d); }
  static addMonths(iso, n) { const d = PeriodKit.dOf(iso); d.setDate(1); d.setMonth(d.getMonth() + n); return PeriodKit.isoOf(d); }
  static monthEnd(iso) { const d = PeriodKit.dOf(iso); d.setMonth(d.getMonth() + 1, 0); return PeriodKit.isoOf(d); }
  static daysIn(a, b) { return Math.round((PeriodKit.dOf(b) - PeriodKit.dOf(a)) / 86400000) + 1; }
  static minIso(a, b) { return a < b ? a : b; }
  static maxIso(a, b) { return a > b ? a : b; }
  static yearBack(iso) { const d = PeriodKit.dOf(iso); d.setFullYear(d.getFullYear() - 1); return PeriodKit.isoOf(d); }
  static dayMon(iso) { const d = PeriodKit.dOf(iso); return `${d.getDate()} ${d.toLocaleDateString([], { month: "short" })}`; }
  static monthName(iso, withYear) { return PeriodKit.dOf(iso).toLocaleDateString([], withYear ? { month: "long", year: "numeric" } : { month: "long" }); }

  /** "16 Nov", "10 – 16 Nov", "28 Oct – 3 Nov", "October" (a whole month), with the year when not this one. */
  static fmtRange(a, b, thisYear = String(new Date().getFullYear())) {
    const yr = !a.startsWith(thisYear) || !b.startsWith(thisYear);
    if (a === b) return PeriodKit.dayMon(a) + (yr ? ` ${a.slice(0, 4)}` : "");
    if (a.endsWith("-01") && b === PeriodKit.monthEnd(a)) return PeriodKit.monthName(a, yr);
    if (a.slice(0, 7) === b.slice(0, 7)) return `${PeriodKit.dOf(a).getDate()} – ${PeriodKit.dayMon(b)}${yr ? ` ${b.slice(0, 4)}` : ""}`;
    return `${PeriodKit.dayMon(a)} – ${PeriodKit.dayMon(b)}${yr ? ` ${b.slice(0, 4)}` : ""}`;
  }

  // ---- moments in Home Assistant's time zone ------------------------------------------------------

  static dayIn(t, tz) {
    try { return new Intl.DateTimeFormat("en-CA", { timeZone: tz || undefined, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(t * 1000)); }
    catch (_e) { return PeriodKit.isoOf(new Date(t * 1000)); }
  }

  static hmIn(t, tz) {
    try { return new Intl.DateTimeFormat("en-GB", { timeZone: tz || undefined, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(t * 1000)); }
    catch (_e) { const d = new Date(t * 1000); return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; }
  }

  /** Seconds at a day's midnight in a time zone; asking the zone's clock twice covers a DST edge. */
  static midnight(iso, tz) {
    const [y, mo, d] = iso.split("-").map(Number);
    const want = Date.UTC(y, mo - 1, d);
    try {
      const f = new Intl.DateTimeFormat("en-US", { timeZone: tz || undefined, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
      let t = want;
      for (let i = 0; i < 3; i++) {
        const p = Object.fromEntries(f.formatToParts(new Date(t)).map((x) => [x.type, x.value]));
        const wall = Date.UTC(Number(p.year), Number(p.month) - 1, Number(p.day), Number(p.hour) % 24, Number(p.minute), Number(p.second));
        if (!Number.isFinite(wall)) throw new Error("unreadable");
        if (wall === want) break;
        t += want - wall;
      }
      return t / 1000;
    } catch (_e) {
      return new Date(y, mo - 1, d).getTime() / 1000;
    }
  }

  /** "30 Nov 14:00 – 20:00", "29 Nov 14:00 – 30 Nov 14:00" */
  static fmtMoments(t0, t1, tz) {
    const a = PeriodKit.dayIn(t0, tz), b = PeriodKit.dayIn(t1, tz);
    const yr = b.slice(0, 4) !== PeriodKit.dayIn(Date.now() / 1000, tz).slice(0, 4) ? ` ${b.slice(0, 4)}` : "";
    return a === b ? `${PeriodKit.dayMon(a)}${yr} ${PeriodKit.hmIn(t0, tz)} – ${PeriodKit.hmIn(t1, tz)}`
      : `${PeriodKit.dayMon(a)} ${PeriodKit.hmIn(t0, tz)} – ${PeriodKit.dayMon(b)}${yr} ${PeriodKit.hmIn(t1, tz)}`;
  }

  // ---- state --------------------------------------------------------------------------------------

  tz() { return this.host.tz?.(); }
  today() { return PeriodKit.dayIn(Date.now() / 1000, this.tz()); }
  /** Now, to the minute: a question about a rolling period stays the same for a minute. */
  now() { return Math.floor(Date.now() / 60000) * 60; }

  state(key, cfg) {
    if (cfg) this.cfg[key] = cfg;
    const c = this.cfg[key] || {};
    if (!this.st[key]) {
      const p = c.initial || (c.presets || ["last7"])[0];
      this.st[key] = { period: this._periodOf(p, c) || { preset: "custom", start: this.today(), end: this.today() }, cmp: { kind: "none" } };
    }
    return this.st[key];
  }

  /** Set a picker from the page (a preset key, or {start, end} days), as if it had been applied. */
  set(key, { period, cmp } = {}, quiet = false) {
    const s = this.state(key), c = this.cfg[key] || {};
    if (period) s.period = typeof period === "string" ? this._periodOf(period, c) || s.period : { preset: "custom", ...period };
    if (cmp) s.cmp = typeof cmp === "string" ? { kind: cmp } : cmp;
    if (!quiet) this._changed(key);
  }

  _hours(preset) { return PeriodKit.PRESETS[preset]?.[1] || null; }

  /** A preset's period: rolling hours, or days; null when it cannot be had (Since, before a takeover). */
  _periodOf(preset, c) {
    if (this._hours(preset)) return { preset, hours: this._hours(preset) };
    const t = this.today(), A = PeriodKit.addDays, M = PeriodKit.addMonths;
    const r = {
      today: [t, t], yesterday: [A(t, -1), A(t, -1)], last7: [A(t, -6), t], last30: [A(t, -29), t], last90: [A(t, -89), t],
      month: [t.slice(0, 8) + "01", t], lastmonth: [M(t, -1), PeriodKit.monthEnd(M(t, -1))],
      since: c.since ? [c.since, t] : null,
    }[preset];
    return r ? { preset, start: r[0], end: r[1] } : null;
  }

  /** The period as moments: rolling hours end now; days run from the first midnight to the one after the last. */
  _window(p) {
    if (p.hours) { const end = this.now(); return [end - p.hours * 3600, end]; }
    if (p.t0 != null) return [p.t0, p.t1];
    const tz = this.tz();
    return [PeriodKit.midnight(p.start, tz), PeriodKit.midnight(PeriodKit.addDays(p.end, 1), tz)];
  }

  _periodLabel(p) {
    if (p.hours) return PeriodKit.PRESETS[p.preset][0];
    if (p.t0 != null) return PeriodKit.fmtMoments(p.t0, p.t1, this.tz());
    if (p.preset === "today" && p.start === this.today()) return "Today";
    if (p.preset === "yesterday") return "Yesterday";
    if (p.preset === "month") return PeriodKit.monthName(p.start);
    if (p.preset === "since") return `Since ${PeriodKit.dayMon(p.start)}`;
    return PeriodKit.fmtRange(p.start, p.end, this.today().slice(0, 4));
  }

  /** The comparison's days (days periods) or moments (hours), or null when there is none. */
  _cmpOf(cmp, p, c) {
    const kind = cmp.kind;
    if (kind === "none" || !kind) return null;
    const hours = p.hours || p.t0 != null;
    if (hours) {
      const [t0, t1] = this._window(p), len = t1 - t0;
      const back = (days) => ({ start: t0 - days * 86400, end: t1 - days * 86400, shiftDays: days });
      if (kind === "previous") return { start: t0 - len, end: t1 - len };
      if (kind === "lastyear") {
        const d = PeriodKit.dayIn(t1, this.tz());
        return back(c.yearDays || PeriodKit.daysIn(PeriodKit.yearBack(d), d) - 1);
      }
      if (kind === "custom" && cmp.start) return back(PeriodKit.daysIn(cmp.start, PeriodKit.dayIn(t1 - 1, this.tz())) - 1);
      if (kind === "before_module" && c.before) return { days: c.before };
      return null;
    }
    const n = PeriodKit.daysIn(p.start, p.end), A = PeriodKit.addDays;
    if (kind === "previous") return { days: [A(p.start, -n), A(p.start, -1)] };
    if (kind === "lastyear") return { days: c.yearDays ? [A(p.start, -c.yearDays), A(p.end, -c.yearDays)] : [PeriodKit.yearBack(p.start), PeriodKit.yearBack(p.end)] };
    if (kind === "custom" && cmp.start) return { days: [cmp.start, cmp.end] };
    if (kind === "before_module" && c.before) return { days: c.before };
    return null;
  }

  _cmpLabel(cmp, p, c) {
    const kind = cmp.kind || "none";
    if (kind === "custom") {
      const r = this._cmpOf(cmp, p, c);
      if (!r) return "Custom range";
      return r.days ? PeriodKit.fmtRange(...r.days, this.today().slice(0, 4)) : `Same hours on ${PeriodKit.dayMon(cmp.start)}`;
    }
    return PeriodKit.COMPARE[kind] || PeriodKit.COMPARE.previous;
  }

  /** What a picker shows, for the page's questions. */
  sel(key, cfg) {
    const s = this.state(key, cfg), c = this.cfg[key] || {}, p = s.period;
    const [start, end] = this._window(p);
    const allowed = c.compare || [];
    const kind = allowed.includes(s.cmp.kind) ? s.cmp.kind : "none";
    const r = kind === "none" ? null : this._cmpOf({ ...s.cmp, kind }, p, c);
    const tz = this.tz();
    const cmp = !r ? { kind: "none", label: PeriodKit.COMPARE.none, days: null, shiftDays: null, start: null, end: null }
      : { kind, label: this._cmpLabel({ ...s.cmp, kind }, p, c), days: r.days || null, shiftDays: r.shiftDays ?? null,
        start: r.days ? PeriodKit.midnight(r.days[0], tz) : r.start, end: r.days ? PeriodKit.midnight(PeriodKit.addDays(r.days[1], 1), tz) : r.end };
    return { preset: p.preset, label: this._periodLabel(p), rolling: !!p.hours, hours: p.hours || null,
      days: p.hours || p.t0 != null ? null : [p.start, p.end], start, end, cmp };
  }

  _changed(key) {
    const c = this.cfg[key];
    if (c?.onChange) c.onChange(this.sel(key));
  }

  // ---- clicks: pp-open (key|range|cmp), pp-close, pp-preset (key|preset), pp-day (key|iso),
  //      pp-month (key|±1), pp-apply (key), pp-step (key|±1) -------------------------------------

  click(act, v) {
    const i = v.indexOf("|");
    const key = i < 0 ? v : v.slice(0, i), arg = i < 0 ? "" : v.slice(i + 1);
    if (!this.cfg[key]) return;
    const o = this.open && this.open.key === key ? this.open : null, d = o?.draft;
    if (act === "pp-open") return this._openPanel(key, arg);
    if (act === "pp-close") { this.open = null; }
    else if (act === "pp-step") return this._step(key, Number(arg));
    else if (act === "pp-preset" && d) this._pickPreset(key, arg);
    else if (act === "pp-day" && d) this._pickDay(key, arg);
    else if (act === "pp-month" && d) d.month = PeriodKit.addMonths(d.month, Number(arg));
    else if (act === "pp-apply" && d) return this._apply(key);
    this.host.render();
  }

  _openPanel(key, which) {
    if (this.open && this.open.key === key && this.open.which === which) { this.open = null; this.host.render(); return; }
    const s = this.state(key), c = this.cfg[key], p = s.period, t = this.today();
    let draft;
    if (which === "range") {
      draft = p.hours ? { preset: p.preset, start: null, end: null, hours: p.hours }
        : p.t0 != null ? { preset: "custom", start: PeriodKit.dayIn(p.t0, this.tz()), end: PeriodKit.dayIn(p.t1 - 1, this.tz()) }
          : { preset: p.preset, start: p.start, end: p.end };
    } else {
      const kind = (c.compare || []).includes(s.cmp.kind) ? s.cmp.kind : "none";
      const r = this._cmpOf({ ...s.cmp, kind }, p, c);
      draft = { preset: kind, start: r?.days?.[0] || (kind === "custom" ? s.cmp.start : null) || null, end: r?.days?.[1] || (kind === "custom" ? s.cmp.end : null) || null };
    }
    draft.half = false;
    draft.month = (draft.end || t).slice(0, 8) + "01";
    this.open = { key, which, draft };
    this.host.render();
  }

  _single(key) {
    // A comparison for a period of hours is the same hours on another day: one day is picked.
    const p = this.state(key).period;
    return this.open?.which === "cmp" && (p.hours || p.t0 != null);
  }

  _pickPreset(key, k) {
    const d = this.open.draft, c = this.cfg[key], p = this.state(key).period;
    d.preset = k; d.half = false; d.hours = null;
    if (this.open.which === "range") {
      const r = this._periodOf(k, c);
      if (r?.hours) { d.hours = r.hours; d.start = d.end = null; }
      else if (r) { d.start = r.start; d.end = r.end; d.month = r.end.slice(0, 8) + "01"; }
    } else if (k === "none") {
      d.start = d.end = null;
    } else if (k !== "custom") {
      const r = this._cmpOf({ kind: k }, p, c);
      if (r?.days) { d.start = r.days[0]; d.end = r.days[1]; d.month = d.end.slice(0, 8) + "01"; }
      else if (r) { d.start = d.end = PeriodKit.dayIn(r.end - 1, this.tz()); d.month = d.end.slice(0, 8) + "01"; }
    }
  }

  _pickDay(key, iso) {
    const d = this.open.draft, c = this.cfg[key];
    if (this._single(key)) { d.start = d.end = iso; d.half = false; }
    else if (d.half && d.start) {
      let a = PeriodKit.minIso(d.start, iso), b = PeriodKit.maxIso(d.start, iso);
      if (c.maxDays && PeriodKit.daysIn(a, b) > c.maxDays) { if (iso < d.start) a = PeriodKit.addDays(b, -(c.maxDays - 1)); else b = PeriodKit.addDays(a, c.maxDays - 1); }
      d.start = a; d.end = b; d.half = false;
    } else { d.start = d.end = iso; d.half = true; }
    d.preset = "custom"; d.hours = null;
  }

  _apply(key) {
    const o = this.open, d = o.draft, s = this.state(key);
    if (o.which === "range") {
      if (d.hours) s.period = { preset: d.preset, hours: d.hours };
      else if (d.start) s.period = { preset: d.preset, start: d.start, end: d.end };
      else return;
    } else {
      if (d.preset === "custom" && !d.start) return;
      s.cmp = d.preset === "custom" ? { kind: "custom", start: d.start, end: d.end } : { kind: d.preset };
    }
    this.open = null;
    this._changed(key);
    this.host.render();
  }

  /** ‹ › a period's length earlier or later: a month by months, rolling hours to the hours before. */
  _step(key, dir) {
    const s = this.state(key), c = this.cfg[key], p = s.period, t = this.today();
    if (p.hours || p.t0 != null) {
      const [t0, t1] = this._window(p), len = t1 - t0, now = this.now();
      if (dir > 0 && t1 >= now) return;
      const a = t0 + dir * len, b = t1 + dir * len;
      // Back at now: the rolling preset it came from again.
      s.period = b >= now - 60 ? { preset: p.from || p.preset, hours: len / 3600 } : { preset: "moments", from: p.from || p.preset, t0: a, t1: b };
    } else {
      let start, end;
      if (p.start.endsWith("-01") && (p.end === PeriodKit.monthEnd(p.start) || p.preset === "month")) {
        start = PeriodKit.addMonths(p.start, dir);
        end = PeriodKit.minIso(PeriodKit.monthEnd(start), t);
      } else {
        const n = PeriodKit.daysIn(p.start, p.end);
        start = PeriodKit.addDays(p.start, dir * n);
        end = PeriodKit.addDays(p.end, dir * n);
      }
      if (start > t || (dir < 0 && c.first && end < c.first)) return;
      end = PeriodKit.minIso(end, t);
      const preset = (c.presets || []).filter((k) => !this._hours(k) && k !== "custom")
        .find((k) => { const r = this._periodOf(k, c); return r && r.start === start && r.end === end; }) || "custom";
      s.period = { preset, start, end };
    }
    this.open = null;
    this._changed(key);
    this.host.render();
  }

  // ---- drawing ------------------------------------------------------------------------------------

  /** The picker: ‹ period › and, when comparisons are offered, "vs" and the comparison. */
  bar(key, cfg) {
    const s = this.state(key, cfg), c = this.cfg[key], p = s.period, E = PeriodKit.esc;
    const o = this.open && this.open.key === key ? this.open.which : null;
    const t = this.today();
    const atEnd = p.hours || (p.t0 != null ? false : p.end >= t);
    const atStart = !p.hours && p.t0 == null && c.first && p.start <= c.first;
    const sel = this.sel(key);
    const cmp = (c.compare || []).length ? `<span class="pk-vs">vs</span>
      <div class="pk-group"><button type="button" class="pk-btn" data-act="pp-open" data-v="${E(key)}|cmp" aria-label="Compare with: ${E(sel.cmp.label)}" aria-haspopup="dialog" aria-expanded="${o === "cmp"}">${E(sel.cmp.label)}</button>${o === "cmp" ? this._panel(key) : ""}</div>` : "";
    return `<div class="pk-bar" data-pk="${E(key)}">
      <div class="pk-group"><button type="button" class="pk-nav" data-act="pp-step" data-v="${E(key)}|-1" aria-label="Previous period" ${atStart ? "disabled" : ""}>‹</button>
        <button type="button" class="pk-btn" data-act="pp-open" data-v="${E(key)}|range" aria-label="Period: ${E(sel.label)}" aria-haspopup="dialog" aria-expanded="${o === "range"}">${E(sel.label)}</button>
        <button type="button" class="pk-nav" data-act="pp-step" data-v="${E(key)}|1" aria-label="Next period" ${atEnd ? "disabled" : ""}>›</button>${o === "range" ? this._panel(key) : ""}</div>${cmp}</div>`;
  }

  _panel(key) {
    const o = this.open, d = o.draft, isCmp = o.which === "cmp", c = this.cfg[key], p = this.state(key).period;
    const t = this.today(), tz = this.tz(), E = PeriodKit.esc, K = E(key);
    const first = c.first || null;
    const thisYear = t.slice(0, 4);
    const fr = (a, b) => PeriodKit.fmtRange(a, b, thisYear);
    let presets;
    if (isCmp) {
      presets = (c.compare || []).map((k) => {
        if (k === "none") return [k, "Nothing", "this period only"];
        if (k === "custom") return [k, "Custom range", this._single(key) ? "the same hours on a day you pick" : "pick on the calendar"];
        const r = this._cmpOf({ kind: k }, p, c);
        if (k === "before_module") return [k, "Before this module", r ? `${fr(...r.days)} · estimated` : "this module has not taken over yet", !r];
        const early = r && first && (r.days ? r.days[0] : PeriodKit.dayIn(r.start, tz)) < first;
        const what = !r ? "" : r.days ? fr(...r.days) : PeriodKit.fmtMoments(r.start, r.end, tz);
        if (k === "lastyear") return [k, "Same period last year", early || !r ? "not enough data yet" : what, early || !r];
        return [k, "Previous period", `${what} · same length`];
      });
    } else {
      presets = (c.presets || []).map((k) => {
        const label = PeriodKit.PRESETS[k]?.[0] || k;
        if (k === "custom") return [k, label, "pick on the calendar"];
        const r = this._periodOf(k, c);
        if (!r) return [k, label, "this module has not taken over yet", true];
        if (r.hours) return [k, label, "up to now"];
        const meta = k === "since" ? `from ${PeriodKit.dayMon(r.start)}` : k === "lastmonth" ? PeriodKit.monthName(r.start) : fr(r.start, r.end);
        return [k, label, meta];
      });
    }
    const title = isCmp ? "Compare with" : "Show";
    const presetHtml = presets.map(([k, label, meta, dis]) =>
      `<button type="button" class="${d.preset === k ? "on" : ""}" data-act="pp-preset" data-v="${K}|${k}" ${dis ? "disabled" : ""}><span>${E(label)}</span><span class="meta">${E(meta)}</span></button>`).join("");

    // While a range is half picked, days that would make it longer than maxDays are off.
    const far = (iso) => c.maxDays && d.half && d.start && PeriodKit.daysIn(PeriodKit.minIso(iso, d.start), PeriodKit.maxIso(iso, d.start)) > c.maxDays;
    // The same hours on another day: the day these hours end on, or a later one, is not another day.
    const lastDay = this._single(key) ? PeriodKit.dayIn(this._window(p)[1] - 1, tz) : null;
    const month = (m, cls, navPrev, navNext) => {
      const offset = (PeriodKit.dOf(m).getDay() + 6) % 7, last = PeriodKit.monthEnd(m);
      const cells = [];
      for (let i = 0; i < offset; i++) cells.push(`<span class="blank"></span>`);
      for (let iso = m; iso <= last; iso = PeriodKit.addDays(iso, 1)) {
        const off = iso > t || (first && iso < first) || far(iso) || (lastDay && iso >= lastDay);
        let mark = "";
        if (!off && d.start && iso >= d.start && iso <= d.end) mark = iso === d.start || iso === d.end ? "end" : "in";
        cells.push(`<button type="button" class="${mark}${iso === t ? " today" : ""}" data-act="pp-day" data-v="${K}|${iso}" aria-label="${E(PeriodKit.dayMon(iso))}" ${off ? "disabled" : ""}>${PeriodKit.dOf(iso).getDate()}</button>`);
      }
      const back = `<button type="button" data-act="pp-month" data-v="${K}|-1" aria-label="Earlier month" ${!navPrev ? "disabled" : ""}>‹</button>`;
      const fwd = `<button type="button" data-act="pp-month" data-v="${K}|1" aria-label="Later month" ${!navNext ? "disabled" : ""}>›</button>`;
      return `<div class="pk-month${cls}"><div class="pk-mh">${back}<span>${E(PeriodKit.monthName(m, true))}</span>${fwd}</div><div class="pk-grid">${
        ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((w) => `<span class="dow">${w}</span>`).join("")}${cells.join("")}</div></div>`;
    };
    // Two months, ending at the one in view; on a phone only the later one shows.
    const firstMonth = first ? first.slice(0, 8) + "01" : null, thisMonth = t.slice(0, 8) + "01";
    const later = PeriodKit.minIso(d.month, thisMonth), earlier = PeriodKit.addMonths(later, -1);
    const canBack = (m) => !firstMonth || PeriodKit.addMonths(m, -1) >= firstMonth;
    const months = month(earlier, " first", canBack(earlier), false) + month(later, " second", canBack(later) || canBack(earlier), later < thisMonth);

    let selText;
    if (isCmp && d.preset === "none") selText = "No comparison";
    else if (!isCmp && d.hours) selText = `${PeriodKit.PRESETS[d.preset][0]} · up to now`;
    else if (this._single(key) && (d.start || d.preset !== "custom")) {
      const r = this._cmpOf(d.preset === "custom" ? { kind: "custom", start: d.start } : { kind: d.preset }, p, c);
      selText = !r ? "No comparison" : r.days ? `${fr(...r.days)} · ${PeriodKit.daysIn(...r.days)} days`
        : `${PeriodKit.fmtMoments(r.start, r.end, tz)} · ${d.preset === "previous" ? "same length" : "the same hours"}`;
    } else if (!d.start) selText = isCmp && !this._single(key) ? "No comparison" : "Tap a day";
    else if (d.half) selText = `${PeriodKit.dayMon(d.start)} · tap another day for a range`;
    else { const n = PeriodKit.daysIn(d.start, d.end); selText = `${fr(d.start, d.end)} · ${n} ${n === 1 ? "day" : "days"}`; }
    const note = c.note && d.start && !(isCmp && d.preset === "none") ? c.note(d, isCmp) || "" : "";
    const ready = isCmp ? d.preset !== "custom" || !!d.start : !!(d.hours || d.start);
    return `<div class="pk-scrim" data-act="pp-close" data-v="${K}"></div><div class="pk-panel${isCmp ? " cmp" : ""}" role="dialog" aria-label="${title}">
      <div class="pk-presets"><div class="pk-title">${title}</div>${presetHtml}</div>
      <div class="pk-cals"><div class="pk-months">${months}</div>
        <div class="pk-foot"><span class="pk-sel">${E(selText + note)}</span><button type="button" class="pk-act quiet" data-act="pp-close" data-v="${K}">Cancel</button><button type="button" class="pk-act primary" data-act="pp-apply" data-v="${K}" ${ready ? "" : "disabled"}>Apply</button></div></div></div>`;
  }

  /** After a render: an open panel is moved left until it sits on the screen (the phone sheet is full width). */
  place(root) {
    const vw = window.innerWidth || document.documentElement.clientWidth;
    for (const panel of root.querySelectorAll(".pk-panel")) {
      panel.style.transform = "";
      if (getComputedStyle(panel).position === "fixed") continue;
      const box = panel.getBoundingClientRect();
      const over = box.right - (vw - 16);
      const shift = over > 0 ? Math.max(over, 0) : 0;
      const left = box.left - shift;
      const fix = left < 16 ? shift - (16 - left) : shift;
      if (fix > 0) panel.style.transform = `translateX(-${Math.ceil(fix)}px)`;
    }
  }
}
// ===================================================== end of the Period picker kit ===============


// =================================================================================================
// Links kit — the Linked modules section, the same on the Boiler, Underfloor heating and Room
// Thermostat pages (canvas v67, prop `links`). Self-contained, copied whole between the three pages:
// add LK_STYLES to the page's styles, make one `new LinksKit({ self, ws, link, unlink, render })`,
// call `kit.watch(shown)` on every render (it loads `<domain>/links` while shown, every 10 s), draw
// `kit.html()` where the section goes, and send it every click whose data-act starts with "lk-".
// =================================================================================================
const LK_STYLES = `
.sl.lk-sl{gap:10px;height:auto;min-height:20px;overflow:visible;flex-wrap:wrap;white-space:normal}
.lk-iw{position:relative;display:inline-flex;align-items:center;letter-spacing:0;text-transform:none}
.lk-i{width:20px;height:20px;padding:0;border-radius:50%;border:1px solid var(--line);background:transparent;color:var(--muted);font:600 12px/1 Barlow,sans-serif;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;position:relative}
.lk-i::before{content:'';position:absolute;inset:-12px}
.lk-i:hover,.lk-i[aria-expanded="true"]{border-color:var(--accent);color:var(--accent-ink)}
.lk-i:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.lk-pop{position:absolute;top:calc(100% + 8px);left:-8px;z-index:30;width:max-content;max-width:min(320px,calc(100vw - 32px));background:var(--raised);border:1px solid var(--line);border-radius:2px;padding:12px 14px;display:flex;flex-direction:column;gap:6px;font:400 13px/1.45 Barlow,sans-serif;color:var(--ink);white-space:normal;text-align:left;box-shadow:0 8px 24px rgba(0,0,0,.35)}
.lk-pop b{font-weight:600}
.lk-row{display:flex;flex-direction:column;gap:10px;padding:16px 20px}
.lk-row + .lk-row{border-top:1px solid var(--line)}
.lk-head{display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px}
.lk-head .spacer{flex:1}
.lk-name{font:600 15px/1.2 Barlow}
.lk-pill{min-width:0}
.lk-sec{display:inline-flex;align-items:center;gap:6px;font:400 12px/1 Barlow;color:var(--muted)}
.lk-sec i{width:9px;height:7px;border:1.5px solid var(--ok);border-radius:1px;position:relative;margin-top:4px}
.lk-sec i::before{content:'';position:absolute;left:50%;transform:translateX(-50%);top:-6px;width:5px;height:5px;border:1.5px solid var(--ok);border-bottom:0;border-radius:3px 3px 0 0}
.lk-flows{display:flex;flex-direction:column;gap:6px}
.lk-flows.off{opacity:.6}
.lk-flow{display:grid;grid-template-columns:170px minmax(0,1fr);gap:12px;font:400 14px/1.45 Barlow;color:var(--ink)}
.lk-dir{font:600 12px/1.6 Barlow;color:var(--muted)}
.lk-note{font:400 13px/1.45 Barlow;color:var(--pending)}
.lk-tip{font:400 12px/1.4 Barlow;color:var(--muted)}
.lk-facts{display:flex;flex-wrap:wrap;gap:4px 16px;font:400 12px/1.4 Barlow;color:var(--muted)}
.lk-facts span + span::before{content:'·';margin-right:16px;margin-left:-8px;color:var(--disabled)}
.lk-confirm{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;padding:12px 14px;background:var(--wash);box-shadow:inset 3px 0 0 var(--accent)}
.lk-ct{flex:1 1 280px;display:flex;flex-direction:column;gap:4px;font:400 13px/1.45 Barlow;color:var(--ink)}
.lk-ct b{font-weight:600;font-size:14px}
.lk-cb{display:flex;gap:8px;margin-left:auto}
.btn.lk-unlink{background:transparent;border-color:var(--danger);color:var(--danger)}
@container page (max-width:760px){
 .lk-row{padding:14px 16px}
 /* The (i) ends the heading on a phone: the popover opens leftwards, so it stays on screen
    (the canvas opens it rightwards, past the screen edge). */
 .lk-pop{left:auto;right:-8px}
 .lk-head > .btn{margin-left:auto}
 .lk-flow{grid-template-columns:minmax(0,1fr);gap:2px}
 .lk-facts span + span::before{display:none}
 .lk-facts{flex-direction:column}
}
`;

const LK_DOMAINS = { rt: "room_thermostat", boiler: "ebus_boiler", ufh: "underfloor_heating" };
const LK_KEYS = { room_thermostat: "rt", ebus_boiler: "boiler", underfloor_heating: "ufh" };
const LK_NAMES = { rt: "Room Thermostat", boiler: "Boiler", ufh: "Underfloor heating" };
// What flows, per direction: LK_FLOW[from][to]. Wording from the canvas, verbatim.
const LK_FLOW = {
  rt: { boiler: "Rooms that want heat ask the Boiler for it every minute. The Boiler picks the flow temperature; the warmest request wins.",
    ufh: "Rooms heated by the floor tell Underfloor heating when they want heat; it opens their loops." },
  boiler: { rt: "The Boiler reports its state and the flow it is sending, so each room can show whether heat is on its way.",
    ufh: "The Boiler reports its flow and burner state, so Underfloor heating can check the floor got warm water." },
  ufh: { rt: "Underfloor heating reports which loops are open and how warm the floor water is, room by room.",
    boiler: "While any loop is open, Underfloor heating asks the Boiler for the floor’s water temperature." },
};
// How the receiving side treats requests (shown on the receiving page).
const LK_RECV = {
  boiler: { rt: "Room Thermostat’s rooms ask for heat. Requests stop counting after 10 min without a renewal.",
    ufh: "Underfloor heating asks for floor water while loops are open. Requests stop counting after 10 min without a renewal." },
  ufh: { rt: "Room Thermostat tells each loop’s areas when they want heat. With no news for 10 min a loop counts as no demand and closes." },
};
const LK_UNLINK = {
  "rt-boiler": "Rooms will stop asking the Boiler for heat. The boiler then runs on its own settings.",
  "rt-ufh": "Rooms will stop telling Underfloor heating when they want heat. Its loops then stay as you set them on its page.",
  "boiler-rt": "Room Thermostat’s rooms will stop asking for heat. The boiler then runs on its own settings unless Underfloor heating asks.",
  "boiler-ufh": "Underfloor heating will stop asking for floor water. The floor then only gets heat when something else makes the boiler run.",
  "ufh-rt": "Rooms will stop opening and closing loops. Loops then stay as you set them on this page; the supply guard still applies.",
  "ufh-boiler": "The floor will stop asking the Boiler for water. Loops can still open, but the boiler only runs when something else asks.",
};
const LK_INFO = "Modules talk to each other only through Home Assistant, never directly. Only a Home Assistant admin can link or unlink them. Every request has to be renewed; one that is not renewed within 10 minutes stops counting. The module that receives a request always applies its own safety limits, whatever it is asked.";
const lkEsc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

class LinksKit {
  /** self: "rt" | "boiler" | "ufh"; ws(msg) → Promise (throws on error); link(domain), unlink(domain) → Promise. */
  constructor({ self, ws, link, unlink, render }) {
    Object.assign(this, { self, ws, link, unlink, render });
    this.data = null;
    this.info = false;
    this.confirm = null; // the domain whose Unlink is being confirmed
    this.busy = null;
    this.err = {};
    this._timer = null;
  }

  /** Loads while shown, again every 10 s for the ages; stops when hidden. Cheap to call on every render. */
  watch(shown) {
    if (shown && !this._timer) {
      this.load();
      this._timer = setInterval(() => this.load(), 10000);
    } else if (!shown && this._timer) {
      clearInterval(this._timer);
      this._timer = null;
      this.info = false;
      this.confirm = null;
    }
  }

  stop() { this.watch(false); }

  async load() {
    try {
      this.data = await this.ws({ type: `${LK_DOMAINS[this.self]}/links` });
      this.err.load = null;
    } catch (err) {
      this.err.load = err?.message || String(err);
    }
    this.render();
  }

  static ago(at, now) {
    const s = Math.max(0, Math.round(now - at));
    return s < 60 ? `${s} s ago` : s < 3600 ? `${Math.floor(s / 60)} min ago` : `${Math.floor(s / 3600)} h ago`;
  }

  /** What came across the link lately, in the pair's words (the same on both of its pages). */
  facts(o, m, now) {
    const f = m.facts || {};
    const pair = [this.self, o].sort().join("-");
    const n = f.count ?? 0;
    if (pair === "boiler-rt") {
      return `${f.at ? "Last request " + LinksKit.ago(f.at, now) : "No request yet"} · ${n ? `${n} ${n === 1 ? "room" : "rooms"} asking` : "no rooms asking"}`;
    }
    if (pair === "rt-ufh") {
      return `${f.at ? "Last update " + LinksKit.ago(f.at, now) : "No update yet"} · ${n ? `${n} ${n === 1 ? "area wants" : "areas want"} heat` : "no areas want heat"}`;
    }
    return `${f.at ? "Last request " + LinksKit.ago(f.at, now) : "No request yet"} · ${typeof f.flow === "number" ? `asking ${Math.round(f.flow)} °C` : "not asking now"}`;
  }

  html() {
    const self = this.self;
    const head = `<div class="sl lk-sl">Linked modules <span class="est">— what each module sends and receives</span><span class="lk-iw"><button type="button" class="lk-i" aria-label="How linking works" aria-expanded="${this.info}" data-act="lk-info">i</button>${this.info
      ? `<div class="dd-scrim" data-act="lk-info-close"></div><div class="lk-pop" role="dialog"><b>How linking works</b><span>${LK_INFO}</span></div>` : ""}</span></div>`;
    if (!this.data) {
      return `<section>${head}<div class="band"><div class="lk-row"><div class="${this.err.load ? "lk-note" : "lk-dir"}">${lkEsc(this.err.load || "Loading…")}</div></div></div></section>`;
    }
    const now = Date.now() / 1000;
    const rows = this.data.modules.map((m) => {
      const o = LK_KEYS[m.domain];
      if (!o) return "";
      const status = m.state;
      const linked = status === "linked";
      const confirm = this.confirm === m.domain && linked;
      const pill = { linked: "Linked", none: "Not linked", missing: "Not installed", update: "Update needed" }[status];
      const pillCls = "status " + (linked ? "online" : status === "update" ? "waiting" : "offline") + " lk-pill";
      const note = status === "none" ? "Not linked: nothing flows between the two. Link them to start."
        : status === "missing" ? `${LK_NAMES[o]} is not installed in Home Assistant. Install it from HACS, then link it here.`
        : status === "update" ? `Needs ${LK_NAMES[o]} ${m.needs} or newer (installed: ${m.version}). Nothing flows until it is updated.` : "";
      const flows = status === "missing" ? "" : `<div class="lk-flows${linked ? "" : " off"}">${[
        ["To " + LK_NAMES[o], LK_FLOW[self][o]],
        ["From " + LK_NAMES[o], (LK_RECV[self] && LK_RECV[self][o]) || LK_FLOW[o][self]],
      ].map(([dir, text]) => `<div class="lk-flow"><span class="lk-dir">${dir}</span><span>${text}</span></div>`).join("")}</div>`;
      const busy = this.busy === m.domain;
      const act = linked ? ["Unlink", "btn sm quiet", "lk-ask"] : status === "none" ? [busy ? "Linking…" : "Link", "btn sm", "lk-link"]
        : [status === "missing" ? "How to install" : "Update in HACS", "btn sm", "lk-hacs"];
      const facts = linked ? `<div class="lk-facts"><span>${lkEsc(this.facts(o, m, now))}</span><span>${LK_NAMES[self]} ${lkEsc(this.data.version)} · ${LK_NAMES[o]} ${lkEsc(m.version)}</span></div>` : "";
      // Older than it could be, though everything flows: what updating it adds.
      const tip = linked && m.newer ? `<div class="lk-tip">${LK_NAMES[o]} ${lkEsc(m.newer.version)} or newer adds ${lkEsc(m.newer.what)}.</div>` : "";
      const err = this.err[m.domain] ? `<div class="lk-note" role="alert">${lkEsc(this.err[m.domain])}</div>` : "";
      const title = `Unlink ${LK_NAMES[o]}?`;
      return `<div class="lk-row" data-lk="${m.domain}">
        <div class="lk-head"><span class="lk-name">${LK_NAMES[o]}</span><span class="${pillCls}">${pill}</span>${linked
          ? `<span class="lk-sec"><i aria-hidden="true"></i>Only admins can change this link</span>` : ""}<span class="spacer"></span>${confirm ? ""
          : `<button class="${act[1]}" data-act="${act[2]}" data-v="${m.domain}"${busy ? " disabled" : ""}>${act[0]}</button>`}</div>
        ${flows}${note ? `<div class="lk-note">${lkEsc(note)}</div>` : ""}${tip}${facts}${err}
        ${confirm ? `<div class="lk-confirm" role="alertdialog" aria-label="${title}"><div class="lk-ct"><b>${title}</b><span>${LK_UNLINK[self + "-" + o]}</span></div>
          <div class="lk-cb"><button class="btn sm quiet" data-act="lk-keep" data-v="${m.domain}">Keep linked</button><button class="btn sm lk-unlink" data-act="lk-unlink" data-v="${m.domain}"${busy ? " disabled" : ""}>Unlink</button></div></div>` : ""}
      </div>`;
    }).join("");
    return `<section>${head}<div class="band">${rows}</div></section>`;
  }

  async click(act, v) {
    if (act === "lk-info") this.info = !this.info;
    else if (act === "lk-info-close") this.info = false;
    else if (act === "lk-ask") { this.confirm = v; this.err[v] = null; }
    else if (act === "lk-keep") this.confirm = null;
    else if (act === "lk-hacs") {
      // HACS is where every module is installed and updated.
      history.pushState(null, "", "/hacs/dashboard");
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
      return;
    } else if (act === "lk-link" || act === "lk-unlink") {
      this.busy = v;
      this.err[v] = null;
      this.render();
      try {
        await (act === "lk-link" ? this.link(v) : this.unlink(v));
        this.confirm = null;
      } catch (err) {
        this.err[v] = err?.message || String(err);
      }
      this.busy = null;
      await this.load();
      return;
    }
    this.render();
  }
}


class BackupPowerPage extends HTMLElement {
  constructor() {
    super();
    this._root = this.attachShadow({ mode: "open" });
    this._s = { tab: tabFromHash() || "Now", openInfo: null, openDd: null, pk: null, pkq: "", group: "day", addPhone: false, busy: null };
    this._dz = null; // the danger-zone change being confirmed: { key, from, to }
    this._dzOk = {}; // danger-zone values confirmed into the draft since the last save
    this._data = null;
    this._settings = null;
    this._cands = {};
    this._draft = null;
    this._error = null;
    this._fieldErr = null;
    this._found = null;
    this._links = null;
    // The Chart kit keeps what each chart shows (zoom, the moment read, hidden series) across redraws.
    this._ck = new ChartKit({ render: () => this._render() });
    // The Period picker kit keeps History's period and comparison ("hx").
    this._pk = new PeriodKit({ render: () => this._render(), tz: () => this._tz() });
    // The Links kit: Settings · Linked modules. None of the heating modules relates to Backup power, so the
    // kit is handed none of them; NSPanel Companion is shown beside it as used for questions.
    this._lk = new LinksKit({ self: "bp", render: () => this._render(),
      ws: () => this._hass.callWS({ type: `${BP}/links` }).then((r) => { this._links = r; return { ...r, modules: [] }; }),
      link: (domain) => this._hass.callWS({ type: `${BP}/link`, domain }),
      unlink: (domain) => this._hass.callWS({ type: `${BP}/unlink`, domain }) });
    this._root.addEventListener("click", (e) => {
      const sb = e.target.closest(".sb");
      if (sb) { if (e.detail === 0) this._stepBy(sb, Number(sb.dataset.sb)); return; }
      const open = this._s.openInfo, inside = e.target.closest(".info-wrap, .info-pop");
      this._click(e);
      // An (i) bubble closes on a click anywhere else, like the Linked modules one.
      if (open && !inside && this._s.openInfo === open) this._set({ openInfo: null });
      if (this._s.tlPick && !e.target.closest(".tl-hit")) this._set({ tlPick: null });
    });
    // Today and tomorrow: with a mouse, a thin line and the time under the pointer.
    this._root.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse") return;
      const bar = e.target.closest?.(".tl-bar");
      for (const c of this._root.querySelectorAll(".tl-cur")) if (c.parentElement !== bar) c.remove();
      if (!bar) return;
      const box = bar.getBoundingClientRect(), f = Math.max(0, Math.min(1, (e.clientX - box.left) / box.width));
      const d0 = Number(bar.dataset.d0), d1 = Number(bar.dataset.d1);
      let cur = bar.querySelector(".tl-cur");
      if (!cur) { cur = document.createElement("div"); cur.className = "tl-cur"; cur.innerHTML = "<span></span>"; bar.append(cur); }
      cur.style.left = `${(f * 100).toFixed(2)}%`;
      cur.firstChild.textContent = this._hm(d0 + f * (d1 - d0));
    });
    this._root.addEventListener("pointerleave", () => { for (const c of this._root.querySelectorAll(".tl-cur")) c.remove(); }, true);
    this._root.addEventListener("keydown", (e) => {
      if (this._dz) {
        // The confirmation holds the keyboard: Escape cancels, Tab stays on its two buttons.
        if (e.key === "Escape") { e.preventDefault(); this._dzDone(false); }
        else if (e.key === "Tab") {
          e.preventDefault();
          const next = this._root.activeElement?.id === "dz-cancel" ? "dz-ok" : "dz-cancel";
          this._root.getElementById(next)?.focus();
        }
        return;
      }
      if (e.key === "Escape" && this._s.openInfo && !this._s.openDd) {
        const key = this._s.openInfo;
        this._set({ openInfo: null });
        this._root.querySelector(`.info[data-v="${CSS.escape(key)}"]`)?.focus();
        return;
      }
      if (e.key !== "Escape" || !this._s.openDd) return;
      e.preventDefault();
      const key = this._s.openDd;
      this._set({ openDd: null });
      this._root.querySelector(`.dd-btn[data-v="${key}"]`)?.focus();
    });
    // A changed "Wait for an answer" is confirmed when the viewer leaves its stepper: a tap elsewhere or focus moving on.
    const inMinutes = (el) => !!el?.closest?.(".stp")?.querySelector(Object.keys(DZ_MIN).map((k) => `[data-field="${k}"]`).join(","));
    this._root.addEventListener("pointerdown", (e) => {
      if (!inMinutes(e.target)) this._dzMinutes();
      if (this._dz) return;
      if (e.target.closest(".sb")) this._holdStart(e); else this._ck.down(e);
    });
    this._root.addEventListener("focusout", (e) => {
      if (inMinutes(e.target) && !inMinutes(e.relatedTarget)) this._dzMinutes();
    });
    for (const ev of ["pointerup", "pointercancel", "pointerleave"]) this._root.addEventListener(ev, () => this._holdStop());
    this._onHash = () => { const t = tabFromHash(); if (t && t !== this._s.tab) this._set({ tab: t }); };
    this._root.addEventListener("pointermove", (e) => this._ck.move(e));
    this._root.addEventListener("pointerup", (e) => this._ck.up(e));
    this._root.addEventListener("pointercancel", (e) => this._ck.up(e));
    this._root.addEventListener("wheel", (e) => this._ck.wheel(e), { passive: false });
    this._root.addEventListener("dblclick", (e) => this._ck.dbl(e));
    this._root.addEventListener("input", (e) => this._input(e));
    this._root.addEventListener("change", (e) => this._input(e));
  }

  set hass(value) {
    const first = !this._hass;
    this._hass = value;
    if (first && this.isConnected) this._connect();
  }

  get hass() {
    return this._hass;
  }

  set narrow(_v) {}
  set route(_v) {}
  set panel(_v) {}

  connectedCallback() {
    installFonts();
    window.addEventListener("hashchange", this._onHash);
    if (this._hass) this._connect();
    // The question's countdown, and the subscription's watchdog.
    this._tick = setInterval(() => this._everySecond(), 1000);
    this._render();
  }

  disconnectedCallback() {
    window.removeEventListener("hashchange", this._onHash);
    clearInterval(this._tick);
    this._lk.stop();
    this._holdStop();
    this._unsubscribe();
  }

  _unsubscribe() {
    if (this._unsub) this._unsub.then((u) => u()).catch(() => {});
    this._unsub = null;
  }

  async _connect() {
    if (this._unsub) return;
    this._lastPush = Date.now();
    this._unsub = this._hass.connection.subscribeMessage((data) => {
      this._data = data;
      this._lastPush = Date.now();
      if (this._error === LOST || this._error === UNLOADED) this._error = null;
      if (!this._editing()) this._render();
    }, { type: `${BP}/subscribe` });
    // While reconnecting the notice stays "isn’t running, reconnecting…", not the raw refusal.
    this._unsub.catch((err) => { this._unsub = null; if (this._error !== UNLOADED) this._error = errText(err); this._render(); });
    await this._loadSettings();
  }

  /**
   * The module pushes its data every 15 s. When the entry unloads, the subscription ends with the
   * error code `closed`, which the websocket library swallows for a subscription already running;
   * silence is how the page sees it. Then it subscribes again, until the module answers.
   */
  _everySecond() {
    if (this._hass && this.isConnected && Date.now() - (this._lastPush || 0) > 60000) {
      this._unsubscribe();
      if (this._data) this._error = UNLOADED;
      this._connect();
    }
    if (this._s.tab === "Now" && (this._data?.question || this._data?.grid?.outage || this._data?.test?.status === "waiting")) this._render();
  }

  async _loadSettings() {
    try {
      const r = await this._hass.callWS({ type: `${BP}/settings/get` });
      // A reconnect must not throw away changes being made: the draft is replaced only when clean.
      const dirty = this._draft && this._settings ? this._dirty() : 0;
      this._settings = r.settings;
      this._cands = r.candidates || {};
      if (!this._draft || !dirty) this._draft = JSON.parse(JSON.stringify(this._settings));
    } catch (err) {
      if (this._error !== UNLOADED) this._error = errText(err);
    }
    this._render();
  }

  _editing() {
    const a = this._root.activeElement;
    return a && (a.tagName === "INPUT" || a.tagName === "SELECT");
  }

  _set(patch) {
    Object.assign(this._s, patch);
    if (patch.tab && location.hash.slice(1).toLowerCase() !== patch.tab.toLowerCase()) {
      try { history.replaceState(history.state, "", location.pathname + location.search + "#" + patch.tab.toLowerCase()); } catch (_e) { /* an embedding that forbids it */ }
    }
    if ((patch.tab === "Settings" || patch.tab === "Drawing") && this._settings && !this._dirty()) this._draft = JSON.parse(JSON.stringify(this._settings));
    this._render();
  }

  async _ws(msg) {
    try {
      this._error = null;
      return await this._hass.callWS(msg);
    } catch (err) {
      this._error = errText(err);
      this._render();
      return null;
    }
  }

  _tz() { return this._hass?.config?.time_zone; }

  _today() { return PeriodKit.dayIn(Date.now() / 1000, this._tz()); }

  /** "16:03", in Home Assistant's time zone. */
  _hm(t) { return t == null ? "—" : PeriodKit.hmIn(t, this._tz()); }

  /** "2 Dec", in Home Assistant's time zone. */
  _dm(t) { const [, m, d] = PeriodKit.dayIn(t, this._tz()).split("-").map(Number); return `${d} ${MONTHS[m - 1]}`; }

  /** "16:03" today, "1 Dec 16:03" before. */
  _when(t) { return PeriodKit.dayIn(t, this._tz()) === this._today() ? this._hm(t) : `${this._dm(t)} ${this._hm(t)}`; }

  /** "Wed 2 Dec". */
  _dayName(t) { return dayLabel(dOf(PeriodKit.dayIn(t, this._tz()))); }

  /** Local midnight of the day t is in, and of the next one. */
  _dayBounds(t) {
    const iso = PeriodKit.dayIn(t, this._tz());
    return [PeriodKit.midnight(iso, this._tz()), PeriodKit.midnight(PeriodKit.addDays(iso, 1), this._tz())];
  }

  /** A window's end: "24:00" when it ends at the next midnight. */
  _end(t, dayEnd) { return Math.abs(t - dayEnd) < 30 ? "24:00" : this._hm(t); }

  _win(w, dayEnd) { return `${this._hm(T(w.start))}–${this._end(T(w.end), dayEnd ?? this._dayBounds(T(w.start))[1])}`; }

  // ---- what the house is, from Home Assistant ------------------------------------------------------

  _saved() { return this._settings || {}; }

  _state(id) { return id ? this._hass?.states?.[id] : null; }

  /** The battery's name: the device its AC switch belongs to ("DELTA 2 Max"). */
  _batteryName() {
    const id = this._saved().ac_entity;
    const dev = this._hass?.devices?.[this._hass?.entities?.[id]?.device_id];
    return dev ? dev.name_by_user || dev.name || "" : "";
  }

  /** A phone's name from its notify service: the mobile app device it belongs to ("iPhone Alex"). */
  _phoneName(svc) {
    const key = svc.replace(/^notify\./, "").replace(/^mobile_app_/, "");
    for (const d of Object.values(this._hass?.devices || {})) {
      const n = d.name_by_user || d.name;
      if (n && (slug(n) === key || slug(d.name) === key)) return n;
    }
    return key.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
  }

  _address() {
    const s = this._saved();
    return s.city && s.street ? `${s.city}, ${s.street}${s.house ? " " + s.house : ""}` : "";
  }

  _queues() { return (this._data?.schedule?.queues || []).join(", "); }

  _queueText() {
    const q = this._data?.schedule?.queues || [];
    return q.length ? `${q.length > 1 ? "queues" : "queue"} ${q.join(", ")}` : "";
  }

  /** The latest of today's log entries whose words match. */
  _lastLog(re) {
    const log = this._data?.log || [];
    for (let i = log.length - 1; i >= 0; i--) if (re.test(log[i].text)) return log[i];
    return null;
  }

  _panelsInstalled() {
    return !!(this._links?.modules || []).find((m) => m.domain === "nspanel_companion") || !!this._hass?.services?.nspanel_companion;
  }

  /** Where else a question goes: "iPhone Alex and the panels". */
  _askedOn() {
    const s = this._saved();
    const where = (s.phones || []).map((p) => this._phoneName(p));
    if (s.ask_panels && this._panelsInstalled()) where.push("the panels");
    return where;
  }

  // ---- events ---------------------------------------------------------

  _click(e) {
    const el = e.target.closest("[data-act]");
    if (!el || el.disabled) return;
    const act = el.dataset.act;
    const v = el.dataset.v;
    if (act === "ha-menu") { this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true })); return; }
    if (act.startsWith("ck-")) { this._ck.click(act, v); return; }
    if (act.startsWith("pp-")) { this._pk.click(act, v); return; }
    if (act.startsWith("lk-")) { this._lk.click(act, v); return; }
    const d = this._draft;
    if (act === "dz-ok" || act === "dz-cancel") { this._dzDone(act === "dz-ok"); return; }
    if (act === "noop" || this._dz) return;
    if (act === "tl-pick") { this._set({ tlPick: this._s.tlPick === v ? null : v }); return; }
    if (act === "toggle" && d && DANGER.has(v)) { this._dzAsk(v, d[v] === false); return; }
    if (act === "set" && d && DANGER.has(v.split("|")[0])) {
      const [k, val] = v.split("|");
      if (d[k] !== val) this._dzAsk(k, val);
      return;
    }
    if (act === "dd") this._set({ openDd: this._s.openDd === v ? null : v, openInfo: null });
    else if (act === "dd-close") this._set({ openDd: null });
    else if (act === "dd-pick" && d && v.startsWith("manual:")) {
      // A hand-added device's unit or room: manual:<index>:<unit|area>|<value>; a room may itself hold a "|".
      const bar = v.indexOf("|"), [, idx, f] = v.slice(0, bar).split(":"), val = v.slice(bar + 1), i = Number(idx);
      const change = f === "area" ? { area: val || null } : { unit: val };
      d.manual_devices = (d.manual_devices || []).map((m, j) => (j === i ? { ...m, ...change } : m));
      this._set({ openDd: null });
    }
    else if (act === "dd-pick") { this._set({ openDd: null }); this._root.querySelector(".dd-btn")?.focus(); }
    else if (act === "dd-focus") { e.preventDefault(); this._root.getElementById(v || "bp-src")?.focus(); }
    else if (act === "tab") this._set({ tab: v, openInfo: null, pk: null });
    else if (act === "devices") { this._set({ tab: "Settings", pk: null }); requestAnimationFrame(() => this._root.getElementById("devices")?.scrollIntoView({ block: "start", behavior: "smooth" })); }
    else if (act === "answer") this._answer(v);
    else if (act === "dw-view") this._set({ dwView: v, dwMenu: null });
    else if (act === "dw-menu") this._set({ dwMenu: this._s.dwMenu === v ? null : v });
    else if (act === "dw-menu-close") this._set({ dwMenu: null });
    else if (act === "dw-grp") { const o = this._s.dwGrp || (this._s.dwGrp = new Set()); o.has(v) ? o.delete(v) : o.add(v); this._render(); }
    else if (act === "dw-room") { const o = this._s.dwRooms || (this._s.dwRooms = {}); o[v] = !this._root.querySelector(`.dv-room[data-v="${CSS.escape(v)}"]`)?.getAttribute("aria-expanded")?.startsWith("t"); this._render(); }
    else if (act === "dw-goto") this._dwGoto(v);
    else if (act === "dw-hide" && d) { d.hidden = [...new Set([...(d.hidden || []), v])]; this._set({ dwMenu: null }); }
    else if (act === "dw-show" && d) {
      const x = (this._data?.drawing?.devices || []).find((y) => y.ids.includes(v));
      d.hidden = (d.hidden || []).filter((i) => i !== v && !(x && x.ids.includes(i)));
      this._render();
    }
    else if (act === "log-mode") this._set({ logAll: v === "all" });
    else if (act === "log-open") { const o = this._s.logOpen || (this._s.logOpen = new Set()); o.has(v) ? o.delete(v) : o.add(v); this._render(); }
    else if (act === "log-hist") { this._pk.set("hx", { period: "today" }, true); this._set({ tab: "History" }); window.scrollTo?.(0, 0); }
    else if (act === "check") this._check();
    else if (act === "find") this._find();
    else if (act === "group") { this._s.group = v; this._ck.reset("ob"); this._render(); }
    else if (act === "goto-err") this._gotoErr();
    else if (act === "revert") { this._dzOk = {}; this._root.activeElement?.blur(); this._draft = JSON.parse(JSON.stringify(this._settings)); this._error = null; this._fieldErr = null; Object.assign(this._s, { pk: null, addPhone: false }); this._render(); }
    else if (act === "save") this._save();
    else if (act === "toggle" && d) { d[v] = !d[v]; this._render(); }
    else if (act === "set" && d) { const [k, val] = v.split("|"); d[k] = val; this._render(); }
    else if (act === "phone" && d) {
      // Ticked or not, a phone keeps its place in the list until saved, so ticking it back is no change.
      const order = [...(this._settings.phones || []), ...(d.phones || [])].filter((x, i, a) => a.indexOf(x) === i);
      const on = new Set(d.phones || []);
      on.has(v) ? on.delete(v) : on.add(v);
      d.phones = order.filter((x) => on.has(x));
      this._render();
    }
    else if (act === "pa" && d) { d.phone_alert = v; this._render(); }
    else if (act === "pn-mode" && d) {
      if (v === "all") { this._s.pnMemo = Array.isArray(d.panels) ? d.panels : this._s.pnMemo; d.panels = "all"; }
      else {
        const known = this._panelDevices().map((p) => p.id);
        if (!known.length && !this._s.pnMemo) return; // the radio is disabled then; never an empty list from a list not loaded yet
        d.panels = this._s.pnMemo || known;
      }
      this._render();
    }
    else if (act === "pn-dev" && d && Array.isArray(d.panels)) {
      const on = new Set(d.panels);
      on.has(v) ? on.delete(v) : on.add(v);
      d.panels = this._panelDevices().map((p) => p.id).filter((x) => on.has(x));
      this._render();
    }
    else if (act === "phone-add") this._set({ addPhone: !this._s.addPhone });
    else if (act === "phone-pick" && d) { d.phones = [...(d.phones || []).filter((x) => x !== v), v]; this._set({ addPhone: false }); }
    else if (act === "pk-open") { this._s.pkq = ""; this._set({ pk: this._s.pk === v ? null : v }); }
    else if (act === "pk-pick" && d) { const i = v.indexOf("|"); d[v.slice(0, i)] = v.slice(i + 1); if (this._fieldErr?.field === v.slice(0, i)) this._fieldErr = null; this._set({ pk: null, pkq: "" }); }
    else if (act === "pk-clear" && d) { d[v] = null; this._set({ pk: null }); }
    else if (act === "manual-add" && d) { d.manual_devices = [...(d.manual_devices || []), { id: `m${Date.now().toString(36)}`, name: "", area: null, value: 0, unit: "w" }]; this._render(); }
    else if (act === "manual-rm" && d) { d.manual_devices = (d.manual_devices || []).filter((_m, i) => i !== Number(v)); if (this._fieldErr?.field === "manual_devices") this._fieldErr = null; this._render(); }
    else if (act === "dev-info") this._set({ openInfo: this._s.openInfo === v ? null : v });
    else if (act === "dev-details") {
      const det = !this._detailsOpen();
      try { localStorage.setItem(DET_KEY, det ? "open" : "folded"); } catch (_e) { /* remembered for this visit only */ }
      this._set({ det, openInfo: DETAIL_KEYS.has(this._s.openInfo) ? null : this._s.openInfo, pk: DETAIL_KEYS.has(this._s.pk) ? null : this._s.pk });
    }
    else if (act === "tq-send") this._testCall(`${BP}/test_question`);
    else if (act === "tq-cancel") this._testCall(`${BP}/test_question/cancel`);
  }

  /** To What's drawing › Devices, opened at a device, a model or the plain sockets. */
  _dwGoto(v) {
    const x = (this._data?.drawing?.devices || []).find((y) => y.id === v);
    if (x) (this._s.dwRooms || (this._s.dwRooms = {}))[x.area || "No room"] = true;
    this._set({ tab: "Drawing", dwView: "devices", dwMenu: null });
    if (!v) { window.scrollTo?.(0, 0); return; }
    requestAnimationFrame(() => {
      const el = this._root.querySelector(`[data-dw="${CSS.escape(v)}"]`);
      el?.scrollIntoView({ block: "center", behavior: "smooth" });
      el?.querySelector("input")?.focus({ preventScroll: true });
    });
  }

  async _answer(v) {
    const i = v.indexOf("|");
    const answer = v.slice(0, i), qid = v.slice(i + 1);
    this._s.busy = "answer";
    this._render();
    // No question id: Keep AC on while an unasked turn-off is being retried.
    await this._ws({ type: `${BP}/answer`, question_id: qid || null, answer });
    this._s.busy = null;
    this._render();
  }

  async _check() {
    this._s.busy = "check";
    this._render();
    const r = await this._ws({ type: `${BP}/check_schedule` });
    if (r && !r.ok) this._error = r.error || "The schedule couldn’t be read.";
    this._s.busy = null;
    this._render();
  }

  async _find() {
    const d = this._draft;
    if (!d) return;
    this._s.busy = "find";
    this._found = null;
    this._render();
    try {
      this._found = await this._hass.callWS({ type: `${BP}/find_queue`, city: d.city || "", street: d.street || "", house: d.house || "" });
    } catch (err) {
      this._found = { ok: false, error: errText(err), rows: [] };
    }
    this._s.busy = null;
    this._render();
  }

  _input(e) {
    const el = e.target;
    if (el.dataset.pkSearch) { this._s.pkq = el.value; this._render(); return; }
    if (!this._draft || !el.dataset.field) return;
    const key = el.dataset.field;
    if (el.type === "checkbox") return; // a click
    if (key.startsWith("manual:")) {
      // A hand-added device's field: manual:<index>:<name|area|value|unit>.
      const [, idx, f] = key.split(":"), list = (this._draft.manual_devices || []).map((m) => ({ ...m })), m = list[Number(idx)];
      if (!m) return;
      if (f === "value") { const n = Number(el.value); if (el.value.trim() === "" || !Number.isFinite(n)) return; m.value = n; }
      else if (f === "area") m.area = el.value.trim() || null;
      else m[f] = f === "name" ? el.value : el.value.trim();
      this._draft.manual_devices = list;
      if (this._fieldErr?.field === "manual_devices") this._fieldErr = null;
      if (e.type === "change" || f === "unit") this._render(); else this._refreshSaveBar();
      return;
    }
    if (key.startsWith("dw:") || key.startsWith("dwm:")) {
      // What's drawing › Devices: dw:<on|off>:<device id> or dwm:<on|off>:<model>; empty = not set.
      const [kind, f, ...rest] = key.split(":"), id = rest.join(":"), book = kind === "dwm" ? "model_draws" : "draws";
      const raw = el.value.trim(), n = Number(raw);
      if (raw !== "" && !Number.isFinite(n)) return;
      const next = { ...(this._draft[book] || {}) };
      let cur = { on: null, off: null };
      if (kind === "dw") {
        // A joined device's figures may sit under any of its entries; they move to its own id.
        const x = (this._data?.drawing?.devices || []).find((y) => y.id === id);
        cur = x ? this._dwOwn(x, this._draft) : { ...cur, ...(next[id] || {}) };
        for (const i of x?.ids || []) delete next[i];
      } else cur = { ...cur, ...(next[id] || {}) };
      cur[f] = raw === "" ? null : n;
      if (cur.on == null && cur.off == null) delete next[id]; else next[id] = cur;
      this._draft[book] = next;
      if (e.type === "change") this._render(); else this._refreshSaveBar();
      return;
    }
    if (el.type === "number") {
      const n = Number(el.value);
      if (el.value === "" || !Number.isFinite(n)) return;
      this._draft[key] = n;
    } else this._draft[key] = el.tagName === "SELECT" ? el.value : el.value.trim();
    if (this._fieldErr && this._fieldErr.field === key) { this._fieldErr = null; this._render(); return; }
    if (e.type === "change") this._render();
    else this._refreshSaveBar();
  }

  async _save() {
    const bad = this._checkLimits() || this._crossCheck();
    if (bad) { this._fieldErr = bad; this._render(); requestAnimationFrame(() => this._gotoErr()); return; }
    // A "Wait for an answer" typed but never confirmed (Save pressed straight from the field): confirm first.
    if (this._dzPending()) { this._dzMinutes(); return; }
    // Only what changed is sent: the module checks each field it is given.
    const changed = Object.fromEntries(Object.keys(this._draft).filter((k) => countDiff(this._draft[k], this._settings[k])).map((k) => [k, this._draft[k]]));
    try {
      this._error = null;
      await this._hass.callWS({ type: `${BP}/settings/save`, settings: changed });
      this._settings = JSON.parse(JSON.stringify(this._draft));
      this._dzOk = {};
      this._fieldErr = null;
      this._savedAt = Date.now();
      setTimeout(() => this._render(), 3100);
      this._render();
      this._loadSettings();
    } catch (err) {
      // The module names its fields ("Check charge_start_below"); the page says them as Settings does.
      const code = errCode(err);
      if (code.startsWith("invalid:")) {
        const keys = String(err?.message || err?.error?.message || code.slice(8)).replace(/^Check /, "").split(/,\s*/);
        err = { code, message: `Check ${keys.map((k) => FIELD_LABELS[k] || k).join(", ")}` };
      }
      this._refused(err);
    }
  }

  // ---- danger zone: confirm, then into the draft ------------------------

  /** A danger-zone setting as last confirmed or saved. */
  _dzBase(key) {
    const v = key in this._dzOk ? this._dzOk[key] : this._settings?.[key];
    return key === "ask_keep" ? v !== false : key === "keep_after_min" ? v ?? 0 : v;
  }

  _dzAsk(key, to) {
    this._dz = { key, from: this._dzBase(key), to };
    this._render();
    requestAnimationFrame(() => this._root.getElementById("dz-cancel")?.focus());
  }

  /** "Wait for an answer" changed and not yet confirmed; a value out of range is left to the field's own check. */
  _dzPending() {
    if (!this._draft) return null;
    for (const [k, [lo, hi]] of Object.entries(DZ_MIN)) {
      const n = Number(this._draft[k]);
      if (Number.isInteger(n) && n >= lo && n <= hi && n !== Number(this._dzBase(k))) return k;
    }
    return null;
  }

  /** The minutes ask once the viewer is done with the field: focus or a tap leaves it, or Save. */
  _dzMinutes() {
    const k = this._dzPending();
    if (this._dz || this._s.tab !== "Settings" || !k) return;
    this._dzAsk(k, Number(this._draft[k]));
  }

  _dzDone(ok) {
    const z = this._dz, d = this._draft;
    if (!z) return;
    this._dz = null;
    if (d && ok) { d[z.key] = z.to; this._dzOk[z.key] = z.to; }
    else if (d && z.key in DZ_MIN) d[z.key] = z.from;
    this._render();
    const back = z.key in DZ_MIN ? `[data-field="${z.key}"]` : z.key === "ask_keep" ? `[data-v="ask_keep"]` : `[data-v="keep_answer|${z.to}"]`;
    requestAnimationFrame(() => this._root.querySelector(back)?.focus());
  }

  _dzDialog() {
    const z = this._dz, d = this._draft;
    if (!z || !d) return "";
    const keepAfter = (z.key === "keep_answer" ? z.to : d.keep_answer) === "keep";
    const [title, body, go] = dzWording(z.key, z.from, z.to, keepAfter, this._dzBase("keep_answer_min"), this._dzBase("ask_keep"),
      Number(z.key === "keep_after_min" ? z.to : this._dzBase("keep_after_min")) || 0);
    return `<div class="dz-scrim" data-act="dz-cancel"><div class="dz-dlg" role="alertdialog" aria-modal="true" aria-labelledby="dz-t" aria-describedby="dz-b" data-act="noop">
      <div class="dz-h">${DZ_ICON}<span id="dz-t">${esc(title)}</span></div><div class="dz-b" id="dz-b">${esc(body)}</div>
      <div class="dz-f"><button type="button" class="btn" id="dz-cancel" data-act="dz-cancel">Cancel</button><button type="button" class="btn dz-go" id="dz-ok" data-act="dz-ok">${esc(go)}</button></div></div></div>`;
  }

  /** What one field can't tell: the two charging levels. */
  _crossCheck() {
    const d = this._draft;
    if (d && Number(d.charge_start_below) >= Number(d.charge_stop_at)) {
      return { field: "charge_stop_at", msg: "Stop charging at must be above Start charging below" };
    }
    if (d && (d.manual_devices || []).some((m) => !String(m.name || "").trim())) {
      return { field: "manual_devices", msg: "Name each device on plain sockets, or remove it" };
    }
    return null;
  }

  _openFieldFor(_field) {}


  // ---- settings kit: save bar, steppers, field errors, tab in the address ----------------------

  _dirty() {
    return this._draft && this._settings ? countDiff(this._draft, this._settings) : 0;
  }

  _saveBar() {
    const n = this._dirty();
    const fe = this._fieldErr;
    const saved = this._savedAt && Date.now() - this._savedAt < 3000 && !n;
    const state = fe ? `<button type="button" class="save-state bad" id="save-state" data-act="goto-err">1 problem — ${esc(fe.msg)}</button>`
      : `<span class="save-state${n ? " dirty" : saved ? " ok" : ""}" id="save-state">${n ? `${n} unsaved change${n === 1 ? "" : "s"}` : saved ? "✓ Saved" : "No unsaved changes"}</span>`;
    const off = n ? "" : " disabled";
    // On a phone the bar sits at the bottom of the screen and is there only when it has something
    // to say: a change, a fresh ✓ or a problem. On a desk it stays in the header as it always was.
    const idle = !n && !saved && !fe;
    // The page keeps room under its last row while the bar is up; _render reads this for .bp.
    this._saveRoom = !idle;
    return `<div class="save-bar${idle ? " idle" : ""}">${state}<button class="btn quiet" id="revert-btn" data-act="revert"${off}>Revert</button><button class="btn primary" id="save-btn" data-act="save"${off}>Save</button></div>`;
  }

  _refreshSaveBar() {
    // While typing: patch the count and the buttons only, so the focused field is left alone.
    const st = this._root.getElementById("save-state");
    if (!st || this._fieldErr) return;
    const n = this._dirty();
    st.textContent = n ? `${n} unsaved change${n === 1 ? "" : "s"}` : "No unsaved changes";
    st.className = "save-state" + (n ? " dirty" : "");
    for (const id of ["revert-btn", "save-btn"]) { const b = this._root.getElementById(id); if (b) b.disabled = !n; }
    // Typing a change brings the phone's bottom bar up, and typing it back out puts the bar away:
    // this path never re-renders, so the bar would otherwise stay as the last render left it.
    st.closest(".save-bar")?.classList.toggle("idle", !n);
    st.closest(".bp")?.classList.toggle("save-room", !!n);
  }

  _fieldErrFor(field) {
    return this._fieldErr && this._fieldErr.field === field ? this._fieldErr.msg : "";
  }

  _gotoErr() {
    const fe = this._fieldErr;
    if (!fe) return;
    const el = this._root.querySelector(`[data-field="${CSS.escape(fe.field)}"]`);
    (el?.closest(".field, .row, td, div") || this._root.querySelector(".notice.error"))?.scrollIntoView({ block: "center", behavior: "smooth" });
    if (el) setTimeout(() => el.focus({ preventScroll: true }), 300);
  }

  _checkLimits() {
    // The page knows each field's limits; refuse before asking the server, at the field.
    for (const el of this._root.querySelectorAll("input[data-field]")) {
      const raw = el.value.trim();
      if (raw === "" && el.dataset.nullable) continue;
      const v = Number(raw), min = el.getAttribute("min"), max = el.getAttribute("max");
      const label = el.getAttribute("aria-label") || "This value";
      if (raw === "" || !Number.isFinite(v)) {
        if (el.getAttribute("inputmode") === "decimal" || el.type === "number") return { field: el.dataset.field, msg: `${label}: enter a number` };
        continue;
      }
      if ((min !== null && v < Number(min)) || (max !== null && v > Number(max))) {
        return { field: el.dataset.field, msg: `${label}: ${min !== null && max !== null ? `${min}–${max}` : min !== null ? `at least ${min}` : `at most ${max}`}` };
      }
    }
    return null;
  }

  _refused(err) {
    const code = errCode(err);
    if (code.startsWith("invalid:")) {
      this._fieldErr = { field: code.slice(8), msg: errText(err) };
      this._error = null;
      this._openFieldFor?.(this._fieldErr.field);
    } else {
      this._error = errText(err);
    }
    this._render();
    requestAnimationFrame(() => this._gotoErr());
  }

  _stepBy(btn, dir) {
    const input = btn.parentElement.querySelector("input");
    if (!input || input.disabled) return;
    const step = Number(input.getAttribute("step")) || 1;
    const min = input.getAttribute("min"), max = input.getAttribute("max");
    const cur = input.value.trim() === "" ? (min !== null ? Number(min) : 0) : Number(input.value);
    if (!Number.isFinite(cur)) return;
    const dec = (String(step).split(".")[1] || "").length;
    let v = Math.round((cur + dir * step) / step) * step;
    if (min !== null) v = Math.max(v, Number(min));
    if (max !== null) v = Math.min(v, Number(max));
    input.value = v.toFixed(dec);
    this._input({ target: input, type: "change" });
  }

  _holdStart(e) {
    const btn = e.target.closest(".sb");
    if (!btn || btn.disabled) return;
    e.preventDefault();
    const dir = Number(btn.dataset.sb);
    this._holdStop();
    this._stepBy(btn, dir);
    this._hold = setTimeout(() => { this._hold = setInterval(() => {
      const again = this._root.contains(btn) ? btn : null;
      if (!again || again.disabled) return this._holdStop();
      this._stepBy(again, dir);
    }, 90); }, 450);
  }

  _holdStop() {
    if (this._hold) { clearTimeout(this._hold); clearInterval(this._hold); this._hold = null; }
  }

  // ---- shared pieces --------------------------------------------------

  // ---- render ---------------------------------------------------------

  _render() {
    const tab = this._s.tab;
    this._lk.watch(this.isConnected && tab === "Settings" && !!this._hass);
    const body = !this._data && !this._error
      ? `<main><div class="empty">Connecting to Backup power…</div></main>`
      : !this._data ? "<main></main>" : tab === "Now" ? this._now() : tab === "Drawing" ? this._drawingTab(this._data) : tab === "History" ? this._historyTab() : this._settingsTab();
    // The header and the tabs travel together, so on a phone they can stay at the top as one. The
    // header is drawn first: its save bar says whether the page needs room for it at the bottom.
    this._saveRoom = false;
    const chrome = `<div class="chrome">${this._appbar()}${this._tabs()}</div>`;
    const html = `<style>${STYLES}${CK_STYLES}${PK_STYLES}${LK_STYLES}${PAGE_STYLES}</style><div class="bp${this._saveRoom ? " save-room" : ""}">${chrome}${
      this._error ? `<div class="notice error" role="alert">${esc(this._error)}</div>` : ""}${body}</div>${
      // Outside .bp: its container query would pin a fixed layer to the page instead of the screen.
      tab === "Settings" && this._dz ? `<div class="bp dz-layer">${this._dzDialog()}</div>` : ""}`;
    if (html === this._html) return;
    this._html = html;
    if (!this._root.firstChild) {
      this._root.innerHTML = html;
    } else {
      // Patch in place: only what changed is touched, so the page never jumps to
      // the top and no control is swapped under a finger mid-tap.
      const next = document.createElement("template");
      next.innerHTML = html;
      morphChildren(this._root, next.content);
    }
    this._placePopovers();
  }

  /** A custom dropdown, as Room Thermostat's and Underfloor heating's. Options are [value, label]. */
  _dd(key, opts, value, { aria = "", id = "" } = {}) {
    const open = this._s.openDd === key;
    const cur = opts.find(([v]) => v === value);
    return `<div class="dd${open ? " open" : ""}" data-act="noop"><button type="button" class="dd-btn"${id ? ` id="${id}"` : ""} data-act="dd" data-v="${esc(key)}" aria-haspopup="listbox" aria-expanded="${open}" aria-label="${esc(aria)}">${esc(cur ? cur[1] : "—")}</button>${
      open ? `<div class="dd-scrim" data-act="dd-close"></div><div class="dd-menu" role="listbox" aria-label="${esc(aria)}" data-act="noop">${opts.map(([v, label]) =>
        `<button type="button" class="dd-opt${v === value ? " on" : ""}" role="option" aria-selected="${v === value}" data-act="dd-pick" data-v="${esc(key)}|${esc(v)}">${esc(label)}</button>`).join("")}</div>` : ""}</div>`;
  }

  _placePopovers() {
    // A bubble is nudged sideways until it sits wholly on the screen, 8 px from either edge.
    const vw = window.innerWidth || document.documentElement.clientWidth;
    for (const pop of this._root.querySelectorAll(".info-pop, .lk-pop")) {
      pop.style.transform = "";
      const box = pop.getBoundingClientRect();
      const shift = box.right > vw - 8 ? vw - 8 - box.right : 0;
      const left = box.left + shift;
      const fix = left < 8 ? shift + (8 - left) : shift;
      if (fix) pop.style.transform = `translateX(${Math.round(fix)}px)`;
    }
    // A dropdown menu, too, is nudged until it sits wholly on the screen, 8 px from either edge.
    for (const menu of this._root.querySelectorAll(".dd-menu")) {
      menu.style.maxWidth = `${vw - 16}px`;
      menu.style.transform = "";
      const box = menu.getBoundingClientRect();
      const shift = box.right > vw - 8 ? vw - 8 - box.right : box.left < 8 ? 8 - box.left : 0;
      if (shift) menu.style.transform = `translateX(${Math.round(shift)}px)`;
    }
    this._pk.place(this._root);
  }

  _appbar() {
    const g = this._data?.grid;
    const [pill, cls] = !g ? ["", ""] : g.outage ? ["Power out", "status critical"] : g.state === "present" ? ["Grid on", "status online"] : ["Grid unknown", "status offline"];
    const s = this._saved();
    // What's drawing › Devices edits settings too, so the bar comes along (and stays while a hide is unsaved).
    const right = this._s.tab === "Settings" || (this._s.tab === "Drawing" && (this._s.dwView === "devices" || this._dirty()))
      ? this._saveBar()
      : `<span class="small hide-sm">${esc(this._batteryName())}</span>${this._queueText() ? `<span class="id" title="${esc(`Volynoblenergo · ${this._address()}`)}">${esc(this._queueText())}</span>` : s.use_schedule === false ? `<span class="id">schedule off</span>` : ""}`;
    // ☰ shows only on a phone, where Home Assistant hides its own header and this is the way to its menu.
    return `<div class="appbar"><button type="button" class="bar-icon" data-act="ha-menu" aria-label="Open Home Assistant menu">${BAR_ICONS.menu}</button><span class="mark"></span><div class="appname">Backup power</div>${pill ? `<span class="${cls} bar-grid">${pill}</span>` : ""}<span class="spacer"></span>${right}</div>`;
  }

  _tabs() {
    const dw = this._data?.drawing;
    const bt = this._data?.battery || {};
    const w = dw?.mode === "outage" && dw.total_w != null ? `<span class="tab-w"${bt.old ? ' style="color:var(--muted)"' : ""}>${dw.total_w} W${bt.old && bt.read_at ? ` · ${this._hm(T(bt.read_at))}` : ""}</span>` : "";
    return `<div class="tabs" role="tablist">${["Now", "Drawing", "History", "Settings"].map((t) =>
      `<button class="${t === this._s.tab ? "active" : ""}" role="tab" aria-selected="${t === this._s.tab}" data-act="tab" data-v="${t}">${TAB_NAMES[t] || t}${t === "Drawing" ? w : ""}</button>`).join("")}</div>`;
  }

  // ---- Now ------------------------------------------------------------

  _now() {
    const d = this._data;
    const sec = [];
    if (!d.configured) {
      sec.push(`<section><div class="notice"><div class="grow"><b>Pick the devices first.</b> Choose the grid device, the battery’s AC output and the battery level in Settings › Devices. Until then nothing is switched and nobody is asked.</div><button class="btn sm primary" data-act="devices">Devices</button></div></section>`);
    }
    sec.push(this._askCard(d));
    sec.push(this._problems(d));
    sec.push(this._nextCard(d));
    sec.push(this._powerNow(d));
    sec.push(this._batterySection(d));
    sec.push(this._days(d));
    sec.push(this._logSection(d));
    sec.push(this._diagnostics(d));
    return `<main>${sec.join("")}</main>`;
  }

  // The question, as Home Assistant shows it; phones and panels show the same.
  _askCard(d) {
    const now = Date.now() / 1000;
    const q = d.question;
    const busy = this._s.busy === "answer" ? " disabled" : "";
    if (q) {
      const out = q.kind === "keep";
      const total = Math.max(1, T(q.deadline) - T(q.asked_at));
      const left = Math.max(0, Math.round(T(q.deadline) - now));
      const by = this._hm(T(q.deadline));
      const off = q.default === "off";
      const w = d.next_window && T(d.next_window.start) <= now ? d.next_window : null;
      const text = out
        ? (off ? `The house is running from the battery. If nobody answers by ${by}, AC turns off — and Home Assistant goes off with it. After that, only the battery’s own app or buttons can turn it back on.`
          : `The house is running from the battery. If nobody answers by ${by}, AC stays on until the power is back.`)
        : q.reason === "back" ? `The power has been back for a while and the grid is steady. AC still carries nothing. If nobody answers by ${by}, ${off ? "AC turns off" : "AC stays on"}. Home Assistant stays on either way.`
        : `${q.reason === "removed" ? "The provider took the planned outage off the schedule, and the power is on." : w ? `The outage was planned for ${this._win(w)}, but the power is still on.` : "The planned outage didn’t come: the power is still on."} If nobody answers by ${by}, ${off ? "AC turns off" : "AC stays on"}. Home Assistant stays on either way.`;
      const [yes, no] = out ? [["Keep on", "keep"], ["Turn off", "off"]] : [["Turn off now", "off"], ["Keep on", "keep"]];
      const where = this._askedOn();
      const title = out ? "Power is out. Keep the battery’s AC on?" : q.reason === "back" ? "Power is back. Turn the battery’s AC off?" : q.reason === "removed" ? "The planned outage was taken off the schedule. Turn the battery’s AC off?" : "The planned outage didn’t come. Turn the battery’s AC off?";
      return `<section><div class="askq ${out ? "out" : "idle"}" role="alertdialog" aria-label="${esc(title)}">
        <div class="qhead"><div class="qtitle">${esc(title)}</div><div class="clock"><span class="small">${off ? "AC turns off in" : "Answer within"}</span><b aria-live="polite">${Math.floor(left / 60)}:${pad2(left % 60)}</b></div></div>
        <div class="qbar"><div style="width:${((left / total) * 100).toFixed(1)}%"></div></div>
        <div class="small" style="color:var(--ink)">${esc(text)}</div>
        <div class="qbtns"><button class="btn primary" data-act="answer" data-v="${yes[1]}|${esc(q.id)}"${busy}>${yes[0]}</button><button class="btn" data-act="answer" data-v="${no[1]}|${esc(q.id)}"${busy}>${no[0]}</button>${
          where.length ? `<span class="small">Also asked on ${esc(andList(where))}</span>` : ""}</div></div></section>`;
    }
    const b = d.battery || {};
    if (b.off_retrying) {
      // A turn-off that the battery didn't carry out is tried again; Keep AC on stops trying.
      const why = {
        no_cut: "The battery didn’t confirm it, so AC is still on. The module tries again every 2 min until the planned outage ends. Keep AC on to stop trying.",
        after_restore: "The battery didn’t confirm it, so AC is still on. The module tries again every 2 min now that the power is back. Keep AC on to stop trying.",
      }[b.off_retry_reason] || "The battery didn’t confirm it, so AC is still on and Home Assistant with it. The module tries again every 2 min while the power is out. Keep AC on to stop trying.";
      return `<section><div class="askq ${b.off_retry_reason && b.off_retry_reason !== "outage" ? "idle" : "out"}" role="alertdialog" aria-label="Couldn’t turn AC off">
        <div class="qhead"><div class="qtitle">Couldn’t turn the battery’s AC off. Trying again.</div></div>
        <div class="small" style="color:var(--ink)">${why}</div>
        <div class="qbtns"><button class="btn primary" data-act="answer" data-v="keep|${esc(b.off_retry_question_id || "")}"${busy}>Keep AC on</button><span class="small">Or turn it off with the battery’s own app or buttons.</span></div></div></section>`;
    }
    // Answered: the first answer anywhere counts; it shows here for 10 minutes.
    const a = this._lastLog(/^You (kept AC on|turned AC off)/);
    if (a && now - T(a.at) < 600 && a.kind === "You") {
      const where = (a.why || "").replace(/^Answered on /, "");
      const kept = /kept/.test(a.text);
      const text = kept ? `You kept AC on · ${where}, ${this._hm(T(a.at))}.${d.grid?.outage ? " The battery runs the house until the grid is back." : ""}`
        : `You turned AC off · ${where}, ${this._hm(T(a.at))}. It turns on again if the power goes.`;
      return `<section><div class="answered" role="status"><span class="grow">${esc(text)}</span><span class="status online">Answered</span></div></section>`;
    }
    // A waiting test question takes the same spot, so opening the page from its notification shows it;
    // anything real above (a question, a failing turn-off, an answer) keeps the spot first.
    const t = d.test;
    if (t?.status === "waiting" && t.question_id && t.deadline) {
      const total = Math.max(1, T(t.deadline) - T(t.sent_at));
      const left = Math.max(0, Math.round(T(t.deadline) - now));
      const where = this._askedOn(), late = left === 0 ? " disabled" : busy;
      return `<section><div class="askq idle" role="alertdialog" aria-label="Test: Power is out. Keep the battery’s AC on?">
        <div class="qhead"><div class="qtitle"><span class="status waiting">Test</span> Power is out. Keep the battery’s AC on?</div><div class="clock"><span class="small">Answer within</span><b aria-live="polite">${Math.floor(left / 60)}:${pad2(left % 60)}</b></div></div>
        <div class="qbar"><div style="width:${((left / total) * 100).toFixed(1)}%"></div></div>
        <div class="small" style="color:var(--ink)">A test question, sent at ${esc(this._hm(T(t.sent_at)))} from Settings › Who is asked. Either answer closes it everywhere; nothing is switched.</div>
        <div class="qbtns"><button class="btn primary" data-act="answer" data-v="keep|${esc(t.question_id)}"${late}>Keep on</button><button class="btn" data-act="answer" data-v="off|${esc(t.question_id)}"${late}>Turn off</button>${
          where.length ? `<span class="small">Also asked on ${esc(andList(where))}</span>` : ""}</div></div></section>`;
    }
    return "";
  }

  _problems(d) {
    const ps = [...(d.problems || [])].sort((a, b) => SEVR[a.severity] - SEVR[b.severity]);
    const when = (p) => {
      if (p.key === "wont_last" && d.next_window) return `for ${this._hm(T(d.next_window.start))}`;
      const t = T(p.since);
      if (t == null) return "";
      const today = PeriodKit.dayIn(t, this._tz()) === this._today();
      if (p.key === "nobody_answered" && today) return `today ${this._hm(t)}`;
      return today ? `since ${this._hm(t)}` : `since ${this._dm(t)}`;
    };
    const rows = ps.map((p) => `<div class="row tall"><span class="${SEV[p.severity][0]}">${SEV[p.severity][1]}</span><div class="grow"><div>${esc(p.title)}</div><div class="sub">${esc(p.detail)}</div></div><span class="small">${esc(when(p))}</span></div>`).join("");
    const none = `<div class="row tall"><div class="grow"><div>No problems</div><div class="sub">The battery, the grid device, the charger outlet and the schedule are checked every minute.</div></div></div>`;
    return `<section><div class="sl">Problems <span class="est">· ${ps.length} open · each is also a problem sensor in Home Assistant</span></div><div class="band">${rows || none}</div></section>`;
  }

  /** The last real cut of today that began within planned window `w` (or up to 30 min before it, as
   *  the provider says times can be that far off) and has ended: [start, end] in seconds, or null. */
  _backEarly(d, w) {
    const ws = T(w.start), we = T(w.end);
    const cuts = (d.actual_today || []).filter((o) => o.end && T(o.start) >= ws - 1800 && T(o.start) < we).map((o) => [T(o.start), T(o.end)]);
    return d.grid?.state === "present" && cuts.length ? cuts[cuts.length - 1] : null;
  }

  /** The next outage card: orange later today, red within the hour and during, grey tomorrow, green with nothing planned. */
  _nextCard(d) {
    const now = Date.now() / 1000, s = this._saved(), b = d.battery || {}, sch = d.schedule || {};
    const lvl = b.level, rt = b.runtime_min, pout = b.power_out;
    const qs = this._queues();
    const lead = s.lead_min ?? 10;
    let c, cut;
    const w = d.next_window;
    const readAt = T(b.read_at), oldMin = b.old && readAt ? Math.max(1, Math.round((now - readAt) / 60)) : null;
    const battFact = (tail) => (lvl == null ? null : `Battery ${num(lvl)} %${oldMin ? ` at ${this._hm(readAt)}` : ""}${rt ? ` — ${tail}` : ""}.`);
    if (d.grid?.outage) {
      const since = T(d.grid.outage_since);
      // 15 Dec 2026: a planned cut running past its end read "Unplanned · Not on the schedule" (the
      // window is over, so it isn't the next one): the outage's own window (planned_window) still names it.
      const pw = d.planned_window, over = pw && T(pw.end) <= now ? pw : null;
      const planned = (w && T(w.start) <= now + 1800 && T(w.end) > now ? w : null) || over;
      const onPlan = !planned && !!d.note?.planned;  // planned at the cut, its window since taken off the schedule
      const so = (now - since) / 60, overMin = over ? (now - T(over.end)) / 60 : 0;
      const until = planned ? this._end(T(planned.end), this._dayBounds(T(planned.start))[1]) : null;
      c = { title: "Outage now", lbl: `Power is out · since ${this._hm(since)}`, time: planned ? `${over ? "planned " : ""}until ${until}` : onPlan ? "Planned" : "Unplanned",
        sub: `${planned ? `Planned${qs ? ` · queue ${qs}` : ""}` : onPlan ? "Planned · since taken off the schedule" : "Not on the schedule"}${
          overMin >= 1 ? ` · ${dur(overMin)} over` : so >= 10 && !d.question ? ` · ${dur(so)} so far` : ""}`,
        facts: [b.ac_on === false ? "Battery AC is off: the reserve line has no power." : "The battery is running the house.",
          battFact(oldMin && rt ? `enough until about ${this._hm(readAt + rt * 60)} from then` : d.question || !rt ? `about ${dur(rt)}${pout > 0 ? ` at ${num(pout)} W` : ""}` : `enough until about ${this._hm(now + rt * 60)}`)],
        old: oldMin ? `Reading ${dur(oldMin)} old` : null,
        shift: !!planned, pill: "Now", pillCls: "status critical", cls: "nx crit" };
    } else if (!s.use_schedule) {
      c = { title: "Next outage", lbl: "Outage schedule", time: "Not used", sub: "Turn on the outage schedule in Settings to see planned outages.",
        facts: ["Unplanned outages are still handled: you will be asked whether to keep AC on."], shift: false, pill: "Off", pillCls: "status offline", cls: "nx" };
    } else if (!sch.last_good_at) {
      c = { title: "Next outage", lbl: "Outage schedule", time: "Not read yet", sub: sch.error ? `energy.volyn.ua: ${sch.error}` : this._address() ? "Reading energy.volyn.ua…" : "Enter your address in Settings › Outage schedule.",
        facts: ["Unplanned outages are still handled: you will be asked whether to keep AC on."], shift: false, pill: "Unknown", pillCls: "status offline", cls: "nx" };
    } else if (w && T(w.start) <= now && T(w.end) > now && d.grid?.state === "unknown" && !d.grid?.undetectable) {
      // Home Assistant has just started (or the grid device can't be read for a moment): don't claim the power is on.
      const started = d.diagnostics?.started_at;
      c = { title: "Planned outage", lbl: "Planned · checking the grid", time: this._win(w), sub: `${qs ? `Queue ${qs} · ` : ""}${started && now - T(started) < 900 ? `Home Assistant started at ${this._hm(T(started))}; the grid is read again within a few minutes` : "the grid device can’t be read for a moment"}`,
        facts: [b.ac_on ? "AC is on." : "AC is off.", "Nothing is decided until the grid is read."],
        shift: true, pill: "Checking", pillCls: "status waiting", cls: "nx" };
    } else if (w && T(w.start) <= now && T(w.end) > now && (cut = this._backEarly(d, w))) {
      // A real cut began within the window (or up to 30 min before it) and the power is back already.
      const [ca, cb] = cut;
      const end = this._end(T(w.end), this._dayBounds(T(w.start))[1]);
      const off = this._lastLog(/^Battery AC turned off$/);
      const acFact = d.question?.kind === "off" ? "Asking whether to turn AC off."
        : b.ac_on === false ? (off && T(off.at) >= cb ? `AC turned off at ${this._hm(T(off.at))}, the grid was steady.` : "AC is off.")
          : s.back_ask ? `You’re asked about AC once the grid has been steady for ${s.back_after_min ?? 5} min.`
            : s.back_answer === "keep" ? "AC stays on after the outage, as set."
              : `AC turns off once the grid has been steady for ${s.back_after_min ?? 5} min.`;
      c = { title: "Planned outage", lbl: "Planned · power back early", time: this._win(w),
        sub: `${qs ? `Queue ${qs} · ` : ""}out ${this._hm(ca)}–${this._hm(cb)} (${dur((cb - ca) / 60)}) · planned until ${end}`,
        facts: [acFact, `It may go off again before ${end}.`],
        shift: true, pill: "Back early", pillCls: "status offline", cls: "nx back" };
    } else if (w && T(w.start) <= now) {
      // The planned outage has started on the schedule, but the power is still on.
      const late = (now - T(w.start)) / 60;
      const on = this._lastLog(/^Battery AC turned on$/);
      c = { title: "Planned outage", lbl: "Planned · hasn’t started", time: this._win(w), sub: `${qs ? `Queue ${qs} · ` : ""}power still on ${dur(late)} after the planned start`,
        facts: [b.ac_on ? `AC has been on since ${on ? this._hm(T(on.at)) : this._hm(T(d.state_since))}, just in case.` : "AC is off.",
          d.question?.kind === "off" ? "Asking whether to turn it off." : b.ac_on ? `Asks whether to turn it off ${dur(s.off_wait_min ?? 30)} after the planned start.` : null],
        shift: true, pill: "Didn’t come yet", pillCls: "status waiting", cls: "nx warn" };
    } else if (w) {
      const st = T(w.start), mins = (st - now) / 60;
      const today = PeriodKit.dayIn(st, this._tz()) === this._today();
      const tomorrow = PeriodKit.dayIn(st, this._tz()) === PeriodKit.addDays(this._today(), 1);
      const acAt = this._hm(st - lead * 60);
      const armed = d.state === "armed" && b.ac_on;
      const on = this._lastLog(/^Battery AC turned on$/);
      const acFact = armed ? `AC turned on at ${on ? this._hm(T(on.at)) : this._hm(T(d.state_since))}.` : `AC turns on at ${acAt}${today ? "" : tomorrow ? " tomorrow" : ""}.`;
      const len = (T(w.end) - st) / 60;
      if (today) {
        c = { title: "Next outage", lbl: "Planned · today", time: this._win(w), sub: `${qs ? `Queue ${qs} · ` : ""}${dur(len)}`,
          facts: [acFact, battFact(`about ${dur(rt)}${pout > 0 ? ` at ${num(pout)} W` : ""}`)], shift: true,
          pill: `In ${dur(mins)}`, pillCls: mins <= 60 ? "status critical" : "status waiting", cls: mins <= 60 ? "nx crit" : "nx warn" };
      } else {
        const more = (d.windows_tomorrow || []).filter((x) => T(x.start) > st).map((x) => this._win(x));
        c = { title: "Next outage", lbl: tomorrow ? "Planned · tomorrow" : `Planned · ${this._dayName(st)}`, time: this._win(w),
          sub: `${qs ? `Queue ${qs} · ` : ""}${new Date(dOf(PeriodKit.dayIn(st, this._tz()))).toLocaleDateString("en-GB", { weekday: "long" })} ${this._dm(st)}`,
          facts: [acFact, more.length ? `Then ${andList(more)} tomorrow as well.` : null], shift: true,
          pill: tomorrow ? "Tomorrow" : this._dm(st), pillCls: "status offline", cls: "nx" };
      }
    } else {
      c = { title: "Next outage", lbl: "Today and tomorrow", time: "No outages planned", sub: `${qs ? `Queue ${qs} · ` : ""}checked ${this._hm(T(sch.fetched_at || sch.last_good_at))}`,
        facts: ["Unplanned outages are still handled: you will be asked whether to keep AC on."], shift: false, pill: "Clear", pillCls: "status online", cls: "nx" };
    }
    const stale = sch.stale ? `<div class="nx-warn" role="status"><span class="status waiting">Schedule</span><span>${esc(
      `Couldn’t read the schedule since ${this._hm(T(sch.stale_since))} — energy.volyn.ua doesn’t answer. Showing the one read at ${this._hm(T(sch.last_good_at))}${w ? "; AC still turns on before it" : ""}. Trying again every ${s.refresh_min ?? 30} min.`)}</span></div>` : "";
    return `<section><div class="sl">${esc(c.title)}</div><div class="${c.cls}">
      <div class="when"><span class="lbl">${esc(c.lbl)}</span><span class="time">${esc(c.time)}</span><span class="small">${esc(c.sub)}</span></div>
      <div class="facts">${c.facts.filter(Boolean).map((f) => `<div>${esc(f)}</div>`).join("")}${c.old ? `<div><span class="oldtag">${esc(c.old)}</span></div>` : ""}${c.shift ? `<div class="shift">Volynoblenergo says real times can be 20–30 min off the schedule.</div>` : ""}</div>
      <span class="${c.pillCls}">${esc(c.pill)}</span></div>${stale}</section>`;
  }

  /** What's drawing, its own tab: Drawing now (what the battery carries in an outage, what the battery
   *  line draws otherwise) and Devices, where the draws are set and devices hidden. */
  _drawingTab(d) {
    const t = d.drawing || {};
    const view = this._s.dwView === "devices" ? "devices" : "now";
    const hidden = new Set(this._draft?.hidden || []);
    const n = (t.devices || []).filter((x) => !x.ids.some((i) => hidden.has(i))).length;
    const out = t.mode === "outage" && t.total_w != null;
    const note = view === "devices" ? "The devices on the battery line, found in outages. Set what each draws, then Save. A hidden device never shows on What’s drawing."
      : out ? "Every device that draws something, however little" : "Every device on the battery line that draws something now";
    const head = `<section><div class="dw-head"><div class="seg" role="group" aria-label="What’s drawing">${[["now", "Drawing now"], ["devices", `Devices · ${n}`]].map(([v, l]) =>
      `<button class="${view === v ? "on" : ""}" aria-pressed="${view === v}" data-act="dw-view" data-v="${v}">${esc(l)}</button>`).join("")}</div><span class="small dw-note">${esc(note)}</span></div></section>`;
    if (view === "devices") return `<main>${head}${this._drawingDevices(t)}</main>`;
    if (out) {
      const lvl = d.battery?.level;
      return `<main>${head}<section><div class="sl">On the battery · since ${this._hm(T(d.grid?.outage_since))}${lvl != null ? ` <span class="est">— battery ${num(lvl)} %</span>` : ""}</div>${this._drawingTable(t)}</section>${this._drawingNotes(t)}</main>`;
    }
    return `<main>${head}${this._drawingIdle(t)}</main>`;
  }

  /** Drawing now's rows, less the devices hidden since the last save (the module leaves out the saved ones). */
  _dwRows(t) {
    const hidden = new Set(this._draft?.hidden || []);
    return (t.rows || []).filter((r) => !hidden.has(r.id));
  }

  /** One row of Drawing now: a device, a model's controllers on standby, or a device on a plain socket. */
  _dwRow(r, { total = 0, idle = false } = {}) {
    const open = !!this._s.dwGrp?.has(r.id);
    const w = `${r.kind === "measured" ? "" : "≈"}${fmtW(r.w)} W`;
    const chev = r.members ? `<button type="button" class="dw-chev" data-act="dw-grp" data-v="${esc(r.id)}" aria-expanded="${open}" aria-label="${open ? "Hide" : "Show"} each">${open ? "▾" : "▸"}</button>` : "";
    const nm = `<div class="nm">${chev}<span class="nmt"><span>${esc(r.name)}</span>${r.sub ? `<span class="sub">${esc(r.sub)}</span>` : ""}</span></div>`;
    const pct = total > 0 ? Math.max(r.w > 0 ? 1.5 : 0, Math.min(100, r.w / total * 100)).toFixed(1) : 0;
    const mid = idle ? `<div class="st${r.state === "Off" ? "" : " on"}">${esc(r.state)}</div>`
      : `<div class="dw-bar"><i class="${r.kind === "measured" ? "" : "lr"}" style="width:${pct}%"></i></div>`;
    const each = open ? `<div class="dw-each">${r.members.map((m) => `<span>${esc(m)}</span>`).join("")}</div>` : "";
    return `<div class="dw-item"><div class="dw-row${idle ? " idle" : ""}">${nm}<div class="area small">${esc(r.area || "—")}</div>${mid}<div class="w">${w}</div><div class="how">${esc(r.how)}</div>${idle ? "" : this._dwMenu(r)}
      <div class="area-m">${esc([r.area, idle ? r.state : null, r.how].filter(Boolean).join(" · "))}</div></div>${each}</div>`;
  }

  /** ⋯ on a row of Drawing now: set its draw on Devices, or hide it. */
  _dwMenu(r) {
    const open = this._s.dwMenu === r.id;
    const items = r.id.startsWith("manual:") ? [["dw-goto", "manual", "Edit on Devices…"]]
      : r.id.startsWith("model:") ? [["dw-goto", r.id, "Set the model’s draw…"]]
        : [["dw-goto", r.id, "Set its draw…"], ["dw-hide", r.id, "Hide from What’s drawing"]];
    return `<div class="dw-more"><button type="button" class="dw-dots" data-act="dw-menu" data-v="${esc(r.id)}" aria-haspopup="menu" aria-expanded="${open}" aria-label="More for ${esc(r.name)}">${DOTS_ICON}</button>${
      open ? `<div class="dd-scrim" data-act="dw-menu-close"></div><div class="dd-menu dw-menu" role="menu">${items.map(([a, v, l]) =>
        `<button type="button" class="dd-opt" role="menuitem" data-act="${a}" data-v="${esc(v)}">${esc(l)}</button>`).join("")}</div>` : ""}</div>`;
  }

  _drawingIdle(t) {
    const rows = this._dwRows(t);
    const when = t.learned_at ? ` <span class="est">— worked out in the outages, last on ${this._dm(T(t.learned_at))} at ${this._hm(T(t.learned_at))}</span>` : "";
    if (!(t.devices || []).length && !rows.length) {
      return `<section><div class="sl">On the battery line</div><div class="band"><div class="row tall"><div class="grow"><div>The grid is carrying the house</div><div class="sub">Nothing worked out yet. The list is made in the next outage, three minutes in: every device still reachable while the grid is off is on the battery line. During an outage this tab shows what the battery feeds.</div></div></div></div></section>`;
    }
    const nd = t.no_draw || [], quiet = t.quiet || 0;
    const notListed = [quiet ? `${plural(quiet, "device", "devices")} drawing nothing now` : "",
      nd.length ? `${plural(nd.length, "device", "devices")} on with no draw set (${nd.length > 3 ? `${nd.slice(0, 3).join(", ")} and ${nd.length - 3} more` : andList(nd)})` : ""].filter(Boolean);
    return `<section><div class="sl">On the battery line${when}</div><div class="band">
      <div class="dw-top"><div class="dw-tt">The grid is carrying the house</div><div class="small">${t.on_w ? `If the power went now, about <b>${t.on_w} W</b> would move to the battery, plus what isn’t accounted for.` : "Nothing on the battery line is drawing now."} During an outage this tab shows the battery’s real output.</div></div>
      <div class="dw-row idle head"><div>Device</div><div>Room</div><div>State</div><div class="w">Draw</div><div>How we know</div></div>
      ${rows.map((r) => this._dwRow(r, { idle: true })).join("")}
      ${notListed.length ? `<div class="dw-foot"><div class="grow">Not listed: ${esc(andList(notListed))}.</div>${nd.length ? `<button type="button" class="btn sm" data-act="dw-view" data-v="devices">Set their draws</button>` : ""}</div>` : ""}</div></section>`;
  }

  _drawingTable(t) {
    const total = t.total_w;
    const pct = (w) => total > 0 ? Math.max(w > 0 ? 1 : 0, Math.min(100, Math.round(w / total * 100))) : 0;
    const rows = this._dwRows(t);
    const known = Math.min(t.known_w, total), other = t.other_w ?? 0, nd = t.no_draw || [];
    const why = `Ordinary sockets, chargers, a lamp on no smart switch${nd.length ? ` — and ${plural(nd.length, "device", "devices")} on with no draw set: ${andList(nd)}.` : "."}`;
    const set = nd.length ? ` <button type="button" class="lnk" data-act="dw-view" data-v="devices">Set their draws</button>` : "";
    const over = t.over ? `<div class="dw-foot"><div class="grow">The known draws add up to more than the battery gives: some figures on Devices look too high.</div></div>` : "";
    const early = t.settled ? "" : `<div class="dw-foot"><div class="grow">Working out which devices are on the battery: the list fills in about 3 min into the outage.</div></div>`;
    return `<div class="band">
      <div class="dw-top"><div class="dw-sum"><div><span class="big">${total}</span><span class="unit">W</span><span class="small" style="margin-left:10px">from the battery</span></div>
        <div class="small"><b>${known} W</b> known · <b class="oth">${other} W</b> not accounted for</div></div>
        <div class="dw-split" role="img" aria-label="${esc(`${total} W: ${known} W from known devices, ${other} W not accounted for`)}"><i class="dw-k" style="width:${pct(known)}%"></i><i class="dw-u" style="width:${pct(other)}%"></i></div></div>
      <div class="dw-row head"><div>Device</div><div>Room</div><div></div><div class="w">Draw</div><div>How we know</div><div></div></div>
      <div class="dw-item"><div class="dw-row oth"><div class="nm"><span class="nmt"><span>Not accounted for</span><span class="sub">${esc(why)}${set}</span></span></div><div class="area small">—</div>
        <div class="dw-bar"><i class="dw-u" style="width:${pct(other)}%"></i></div><div class="w">~${other} W</div><div class="how">battery total minus the rest</div><div></div>
        <div class="area-m">${esc(why)}${set}</div></div></div>
      ${rows.map((r) => this._dwRow(r, { total })).join("")}${over}${early}
      <div class="dw-foot"><div class="grow">${rows.length ? `${plural(rows.length, "row", "rows")} that draw something. A device with no number isn’t a row: it is part of Not accounted for.` : "Nothing known draws anything yet."}</div><button type="button" class="btn sm" data-act="dw-view" data-v="devices">Devices and draws</button></div></div>`;
  }

  /** Under the outage table: what a reader may wonder about the rows above, only for the rows there are. */
  _drawingNotes(t) {
    const rows = this._dwRows(t), notes = [];
    if (rows.some((r) => (r.sub || "").startsWith("dimmable"))) notes.push(["A dimmable light", "shows its draw at the brightness it has now: your full-brightness figure × brightness, plus what its controller takes when off."]);
    if (rows.some((r) => r.members)) notes.push(["Controllers of one model that are off but still draw", "are one row, opened with the arrow, so many rows of half a watt don’t bury the big ones."]);
    if (rows.some((r) => (r.sub || "").startsWith("one device"))) notes.push(["One TV, one row.", "Entries Home Assistant keeps for the same device are joined: same name, or the same network address."]);
    return notes.length ? `<div class="dw-notes">${notes.map(([b, s]) => `<span><b>${esc(b)}</b> ${esc(s)}</span>`).join("")}</div>` : "";
  }

  // ---- What's drawing › Devices: the draws, set in the draft and saved with the bar ----------------

  /** A device's own figures in the draft, kept under any of its joined entries' ids. */
  _dwOwn(x, d) {
    const draws = d.draws || {};
    for (const i of [x.id, ...x.ids]) if (draws[i]) return { on: draws[i].on ?? null, off: draws[i].off ?? null };
    return { on: null, off: null };
  }

  /** The line under a device's name: joined from, what it learned, what stands in, and what is missing. */
  _dwSub(x, own, mdl) {
    const parts = [];
    const off = own.off ?? mdl.off ?? null, full = x.dimmable ? " at full" : "";
    if (x.learned_w != null) parts.push(`Learned ≈${fmtW(x.learned_w + (x.dimmable ? 0 : off || 0))} W${full}, from ${plural(x.outages || 1, "outage", "outages")}${own.on != null ? " · yours is used" : ""}`);
    const on = own.on ?? (x.learned_w != null ? x.learned_w + (x.dimmable ? 0 : off || 0) : mdl.on ?? null);
    let warn = false;
    if (on == null) {
      warn = true;
      parts.push(x.dimmable ? `No full-brightness draw set: ${off ? `off it counts ${fmtW(off)} W, ` : ""}on it isn’t known` : "No draw set: not on the tab, part of Not accounted for");
    } else if (own.on == null && x.learned_w == null) {
      parts.push(`Takes the model’s ${fmtW(mdl.on)} W${full} on${off != null && own.off == null ? `, ${fmtW(off)} W off` : ""}`);
    }
    if (x.on && x.dimmable && x.level != null && on != null) parts.push(`now on at ${x.level} % ≈${fmtW(on * x.level / 100 + (off || 0))} W`);
    else if (x.on && x.dimmable && x.level != null) parts.push(`now on at ${x.level} %`);
    else if (!x.on && !warn && off && own.off == null && mdl.off != null) parts.push(`off · ${fmtW(off)} W from the model`);
    return [parts.join(" · "), warn];
  }

  _dwField(field, label, value, { step = 1, placeholder = "?", name = "" } = {}) {
    return `<div class="dv-f f-${field.split(":")[1]}"><span class="dv-fl">${esc(label)}</span>${this._num(field, value, { step, min: 0, max: 3000, unit: "W", aria: `${label}, ${name}`, nullable: true, placeholder })}</div>`;
  }

  _dwDevRow(x, d) {
    const own = this._dwOwn(x, d), mdl = (x.model && (d.model_draws || {})[x.model]) || {};
    const joined = x.sources?.length ? `<div class="sub">${esc(`Joined from ${x.ids.length} entries: ${x.sources.join(", ")}`)}</div>` : "";
    const [sub, warn] = x.metered ? ["", false] : this._dwSub(x, own, mdl);
    const onLabel = x.dimmable ? "At full brightness" : "When on";
    const ph = (v) => (v != null ? fmtW(v) : "?");
    const fields = x.metered ? `<div class="dv-meas small">Measured by its own meter · ${fmtW(x.w ?? 0)} W now</div>`
      : `${this._dwField(`dw:on:${x.id}`, onLabel, own.on, { placeholder: ph(mdl.on), name: x.name })}${this._dwField(`dw:off:${x.id}`, "When off", own.off, { step: 0.1, placeholder: ph(mdl.off), name: x.name })}`;
    return `<div class="dv-row dev" data-dw="${esc(x.id)}"><div class="dv-nm"><div class="dv-t"><span>${esc(x.name)}</span><span class="chip">${esc(x.kind)}</span></div>${joined}${sub ? `<div class="sub${warn ? " warn" : ""}">${esc(sub)}</div>` : ""}</div>${fields}
      <button type="button" class="dv-hide" data-act="dw-hide" data-v="${esc(x.id)}" aria-label="Hide ${esc(x.name)}" title="Hide from What’s drawing">${EYE_OFF_ICON}</button></div>`;
  }

  /** A device with no number of its own, its model's or an outage's: it is in Not accounted for. */
  _dwMissing(x, d) {
    if (x.metered || x.learned_w != null) return false;
    const mdl = (x.model && (d.model_draws || {})[x.model]) || {};
    return this._dwOwn(x, d).on == null && mdl.on == null;
  }

  _drawingDevices(t) {
    const d = this._draft;
    if (!d) return `<section><div class="band"><div class="row"><div class="grow small">Loading settings…</div></div></div></section>`;
    const hidden = new Set(d.hidden || []);
    const all = t.devices || [], devs = all.filter((x) => !x.ids.some((i) => hidden.has(i)));
    const sec = [];
    const models = t.models || [];
    if (models.length) {
      sec.push(`<section><div class="sl">Set once for a model <span class="est">— every device of it takes these, unless you set its own below</span></div><div class="band">
        ${models.map((m) => {
          const f = (d.model_draws || {})[m.key] || {}, onLabel = m.dimmable ? "At full brightness" : "When on";
          const sub = `${plural(m.n, "device", "devices")} · ${m.dimmable ? "dimmable lights: “when on” is at full brightness" : andList(m.names)}`;
          return `<div class="dv-row" data-dw="model:${esc(m.key)}"><div class="dv-nm"><div class="dv-t"><span>${esc(m.name)}</span></div><div class="sub">${esc(sub)}</div></div>${
            this._dwField(`dwm:on:${m.key}`, onLabel, f.on ?? null, { name: m.name })}${this._dwField(`dwm:off:${m.key}`, "When off", f.off ?? null, { step: 0.1, name: m.name })}<span></span></div>`;
        }).join("")}
        <div class="row"><div class="grow small">Only models with more than one device and no meter of their own. A controller that stays on its network with its light off always draws a little: that is its “when off”.</div></div></div></section>`);
    }
    const missing = devs.filter((x) => this._dwMissing(x, d)).length;
    const rooms = new Map();
    for (const x of devs) { const k = x.area || "No room"; if (!rooms.has(k)) rooms.set(k, []); rooms.get(k).push(x); }
    const names = [...rooms.keys()].sort((a, b) => (a === "No room") - (b === "No room") || a.localeCompare(b));
    const open = this._s.dwRooms || (this._s.dwRooms = {});
    const body = !devs.length
      ? `<div class="row"><div class="grow small">${all.length ? "Every device on the battery line is hidden." : "Nothing worked out yet. The list is made in the next outage, three minutes in: every device still reachable while the grid is off is on the battery line."}</div></div>`
      : `<div class="dv-row head"><div>Device</div><div>When on · at full</div><div>When off</div><div></div></div>${names.map((room) => {
        const list = rooms.get(room), miss = list.filter((x) => this._dwMissing(x, d)).length;
        const isOpen = open[room] ?? miss > 0;
        return `<div class="dv-group"><button type="button" class="dv-room" data-act="dw-room" data-v="${esc(room)}" aria-expanded="${isOpen}"><span class="chev">${isOpen ? "▾" : "▸"}</span><b>${esc(room)}</b><span class="small">${plural(list.length, "device", "devices")}</span>${miss ? `<span class="miss">${miss} with no draw set</span>` : ""}</button>${
          isOpen ? list.map((x) => this._dwDevRow(x, d)).join("") : ""}</div>`;
      }).join("")}`;
    sec.push(`<section><div class="sl">By room <span class="est">— ${plural(devs.length, "device", "devices")}${missing ? ` · ${missing} with no draw set` : ""}</span></div><div class="band">${body}</div></section>`);
    sec.push(`<section data-dw="manual"><div class="sl">On plain sockets <span class="est">— added by hand; each counts as always on, at its average draw</span></div><div class="band">${this._manualRows(d)}</div></section>`);
    const byId = (id) => all.find((x) => x.ids.includes(id));
    const hiddenRows = [
      ...(t.left_out || []).map((h) => `<div class="row tall"><div class="grow"><div>${esc(h.name)}</div><div class="sub">Left out automatically: ${esc(h.why)}</div></div></div>`),
      ...(d.hidden || []).map((id) => { const x = byId(id); return `<div class="row tall"><div class="grow"><div>${esc(x ? x.name : "A device no longer found")}</div><div class="sub">${esc(x ? [x.area, "Hidden by you"].filter(Boolean).join(" · ") : "Hidden by you")}</div></div><button type="button" class="btn sm" data-act="dw-show" data-v="${esc(id)}">Show again</button></div>`; }),
    ];
    sec.push(`<section><div class="sl">Hidden <span class="est">— never on What’s drawing; their draw stays in Not accounted for</span></div><div class="band">${hiddenRows.join("")}
      <div class="row"><div class="grow small">Left out without asking, as before: the battery itself, phones, and the house’s own modules (Underfloor heating, Room Thermostat, eBUS boiler). The boiler’s draw is its outlet.</div></div></div></section>`);
    return sec.join("");
  }

  _powerNow(d) {
    const now = Date.now() / 1000, s = this._saved(), b = d.battery || {}, g = d.grid || {}, ch = d.charging || {}, sch = d.schedule || {};
    const w = d.next_window;
    const startBelow = s.charge_start_below ?? 88, stopAt = s.charge_stop_at ?? 95;
    // Grid
    let grid, gridNote;
    if (g.outage) {
      // The outage's own window first: past its end it is still the planned one (15 Dec 2026).
      const pw = d.planned_window && T(d.planned_window.end) <= now ? d.planned_window : null;
      const pl = pw || (w && T(w.start) <= now + 1800 && T(w.end) > now ? w : null);
      grid = "Off";
      gridNote = `Since ${this._hm(T(g.outage_since))} · ${pl ? `planned until ${this._end(T(pl.end), this._dayBounds(T(pl.start))[1])}`
        : d.note?.planned ? "planned" : "not planned"}`;
    } else if (g.state === "present") {
      grid = "On";
      const back = this._lastLog(/^Power back/);
      const out = back && /^Out (.+?)(?: ·|\.|$)/.exec(back.why || "");
      gridNote = back && out && Math.abs(T(back.at) - T(g.since)) < 900 ? `Back since ${this._hm(T(back.at))}, after ${out[1]} off` : `On since ${this._when(T(g.since))}`;
    } else {
      const started = d.diagnostics?.started_at;
      const fresh = started && now - T(started) < 900;
      grid = g.undetectable ? "Unknown" : "Checking";
      gridNote = g.undetectable ? "Can’t be detected · see Problems"
        : fresh ? `Home Assistant started at ${this._hm(T(started))} · read within a few minutes` : "Reading the grid device";
    }
    // Battery AC output
    const acBig = b.ac_on == null ? "—" : b.ac_on ? "On" : "Off";
    let acNote;
    const lead = s.lead_min ?? 10;
    const kept = this._lastLog(/^You kept AC on/);
    const acOn = this._lastLog(/^Battery AC turned on$/);
    const acOff = this._lastLog(/^Battery AC turned off/);
    if (b.off_retrying) acNote = "Turning off · the battery doesn’t confirm it";
    else if (!b.reachable) acNote = "The battery doesn’t answer · see Problems";
    else if (b.ac_on && g.outage) acNote = kept && d.note?.decision === "keep" ? `Kept on by you at ${this._hm(T(kept.at))}` : "The house runs from the battery";
    else if (b.ac_on && w && T(w.start) - lead * 60 - 300 <= now) acNote = `On since ${acOn ? this._hm(T(acOn.at)) : this._hm(T(d.state_since))} · the grid still runs the house`;
    else if (b.ac_on) acNote = s.back_ask ? "You’re asked once the grid is steady" : s.back_answer !== "keep" ? "Turns off once the grid is steady" : "Left on after the outage, as set";
    else if (w && PeriodKit.dayIn(T(w.start), this._tz()) === this._today()) acNote = `Turns on at ${this._hm(T(w.start) - lead * 60)}, ${lead} min before the outage`;
    else if (w) acNote = `Turns on at ${this._hm(T(w.start) - lead * 60)} tomorrow`;
    else if (acOff && /^Grid steady/.test(acOff.why || "")) acNote = `Turned off ${this._hm(T(acOff.at))}, the grid was steady`;
    else acNote = s.use_schedule ? "Nothing planned" : "Turned on only for real outages";
    // Battery level
    const lvl = b.level;
    let battNote;
    const charging = (b.power_in ?? 0) > 10;
    const stopped = this._lastLog(/^Charging stopped/);
    const readAt = T(b.read_at), oldMin = b.old && readAt ? Math.max(1, Math.round((now - readAt) / 60)) : null;
    if (oldMin) battNote = `${charging ? `Was charging at ${num(b.power_in)} W` : (b.power_out ?? 0) > 0 ? `Was giving ${num(b.power_out)} W` : "Nothing moving"} then · nothing new from EcoFlow’s cloud since`;
    else if (charging) battNote = `Charging at ${num(b.power_in)} W${b.time_to_full ? ` · ${stopAt} % by about ${this._hm(now + b.time_to_full * 60)}` : ""}`;
    else if (g.outage && (b.power_out ?? 0) > 0) battNote = `Giving ${num(b.power_out)} W${b.runtime_min ? ` · about ${dur(b.runtime_min)} left` : ""}`;
    else if (b.ac_on && g.state === "present") battNote = "Not giving power · the grid is on";
    else if (stopped && w && /Topping up/.test(this._lastLog(/^Charging started/)?.why || "")) battNote = `Topped up to ${num(lvl)} % for the outage`;
    else battNote = `Not charging · starts below ${startBelow} %`;
    // Charger outlet
    let chg, chgNote;
    if (!s.charger_entity) { chg = "—"; chgNote = "Not picked · Settings › Devices"; }
    else if (s.manage_charging === false) { chg = ch.outlet_on ? "On" : ch.outlet_on === false ? "Off" : "—"; chgNote = "Not managed · switched by hand"; }
    else if (ch.outlet_on && charging) {
      chg = "Charging";
      const st = this._lastLog(/^Charging started/);
      const why = st ? (st.why || "").split(" · battery")[0] : "";
      const lastOut = this._lastLog(/^Power back/);
      chgNote = !st ? "Charging" : /^Topping up/.test(why) ? `${why} · since ${this._hm(T(st.at))}`
        : lastOut && T(lastOut.at) <= T(st.at) ? `Since ${this._hm(T(st.at))}, after ${s.steady_grid_min ?? 5} min of steady grid` : `Since ${this._hm(T(st.at))} · the battery was below ${startBelow} %`;
    } else if (ch.outlet_on) { chg = "On"; chgNote = "The battery takes no power"; }
    else if (ch.outlet_on === false && ch.waits_for_ac) { chg = "Off"; chgNote = "Waits for the battery’s AC to go off"; }
    else if (ch.outlet_on === false) {
      chg = "Off";
      const st = this._lastLog(/^Charging started/);
      chgNote = g.outage ? "No grid" : lvl != null && lvl >= stopAt ? "Full"
        : st && stopped && T(stopped.at) >= T(st.at) ? `Topped up ${this._hm(T(st.at))}–${this._hm(T(stopped.at))}` : `Waiting · starts below ${startBelow} %`;
    } else { chg = "—"; chgNote = "Not reporting"; }
    // Schedule
    const fetched = T(sch.fetched_at);
    const schedLine = !s.use_schedule ? "Not used · only real outages are handled"
      : !this._address() ? "No address yet · Settings › Outage schedule"
        : sch.stale ? `${this._address()}${this._queues() ? ` · queue ${this._queues()}` : ""} · last read ${this._hm(T(sch.last_good_at))} · the site hasn’t answered since ${this._hm(T(sch.stale_since))}`
          : `${this._address()}${this._queues() ? ` · queue ${this._queues()}` : ""}${fetched ? ` · checked ${this._hm(fetched)}${sch.via === "flaresolverr" ? " through FlareSolverr" : ""}, next check ${this._hm(sch.next_at ? T(sch.next_at) : fetched + (s.refresh_min ?? 30) * 60)}` : ""}`;
    const meter = lvl == null ? "" : `<div class="meter${oldMin ? " old" : ""}" role="img" aria-label="${esc(`Battery ${num(lvl)} %, charging starts below ${startBelow} % and stops at ${stopAt} %`)}"><div style="width:${Math.max(0, Math.min(100, lvl))}%"></div><i class="mk a" style="left:${startBelow}%"></i><i class="mk b" style="left:${stopAt}%"></i></div>`
      + `<span class="mkey" aria-hidden="true"><span><i class="a"></i>charging starts below ${startBelow} %</span><span><i class="b"></i>stops at ${stopAt} %</span></span>`
      + (oldMin ? `<span class="oldtag">Read at ${this._hm(readAt)}, ${esc(dur(oldMin))} ago</span>` : "");
    const busy = this._s.busy === "check";
    return `<section><div class="sl">Power now</div><div class="grid g4">
      <div class="cell"><span class="lbl">Grid</span><span class="big">${grid}</span><span class="small">${esc(gridNote)}</span></div>
      <div class="cell"><span class="lbl">Battery AC output</span><span class="big">${acBig}</span><span class="small">${esc(acNote)}</span></div>
      <div class="cell"><span class="lbl">Battery</span><span class="big${oldMin ? " old" : ""}">${num(lvl)}<span class="unit">%</span></span>${meter}<span class="small">${esc(battNote)}</span></div>
      <div class="cell"><span class="lbl">Charger outlet</span><span class="big">${chg}</span><span class="small">${esc(chgNote)}</span></div></div>
      <div class="band" style="border-top:0"><div class="row"><div class="grow"><div>Schedule · Volynoblenergo</div><div class="sub">${esc(schedLine)}</div></div>${
        s.use_schedule ? `<button class="btn sm" data-act="check"${busy ? " disabled" : ""}>${busy ? "Checking…" : "Check now"}</button>` : ""}</div></div></section>`;
  }

  /** The battery's own readings: only those picked in Settings › Devices. */
  _batterySection(d) {
    const s = this._saved(), b = d.battery || {}, now = Date.now() / 1000;
    const pin = b.power_in ?? 0, pout = b.power_out ?? 0;
    const cells = [];
    const cell = (lbl, v, u, note, warn = false) => cells.push(`<div class="cell"><span class="lbl">${esc(lbl)}</span><span class="read${warn ? " warnv" : ""}">${esc(v)}<span class="unit">${esc(u)}</span></span><span class="small">${esc(note)}</span></div>`);
    if (s.battery_temp_entity) cell("Battery temperature", num(b.battery_temp), "°C", `Charges between ${s.battery_cold_c ?? 0} and ${s.battery_hot_c ?? 45} °C`);
    if (s.inverter_temp_entity) cell("Inverter temperature", num(b.inverter_temp), "°C", pout > 0 ? "Under load · normal" : "Normal");
    if (s.health_entity) cell("Battery health", num(b.health), "%", s.cycles_entity && b.cycles != null ? `${num(b.cycles)} charge cycles` : `Warns below ${s.battery_health_pct ?? 80} %`);
    if (s.power_in_entity || s.power_out_entity) {
      cell("Power", num(pin > 0 ? pin : pout), "W", pin > 0 ? `In, from the charger outlet · ${num(pout)} W out` : pout > 0 ? `Out, to the reserve line · ${num(pin)} W in` : "Nothing in or out");
    }
    const rt = b.runtime_min, minD = b.min_discharge;
    if (pin > 10 && b.time_to_full != null) cell("To full", b.time_to_full < 60 ? num(b.time_to_full) : hmin(b.time_to_full), "min", `At ${num(pin)} W, up to ${s.charge_stop_at ?? 95} %`);
    else if (rt != null) {
      const [h, m] = [Math.floor(rt / 60), Math.round(rt % 60)];
      cell(pout > 0 && d.grid?.outage ? "Time left" : "Would last", h ? `${h} h ${pad2(m)}` : String(m), "min",
        pout > 0 ? `At ${num(pout)} W now, down to ${num(minD ?? 0)} %` : "At what the house draws, as the battery works it out");
    } else if (s.time_left_entity) {
      cell("Would last", "—", "", "The battery says only while it powers the house");
    }
    if (s.max_charge_entity || s.min_discharge_entity) cell("Limits on the battery", `${num(b.max_charge)} / ${num(minD)}`, "%", `Charges to ${num(b.max_charge)} % · discharges to ${num(minD)} %`);
    if (s.ac_timeout_entity) {
      const t = b.ac_timeout, n = Number(t), on = (d.problems || []).some((p) => p.key === "ac_timeout_on");
      cell("Battery’s AC timeout", t == null || ["unavailable", "unknown"].includes(t) ? "—" : Number.isFinite(n) ? String(n) : String(t), Number.isFinite(n) ? "min" : "",
        on ? "Can turn AC off by itself · see Problems"
          : t == null || ["unavailable", "unknown"].includes(t) ? "Not reporting"
            : ["never", "0", "off"].includes(String(t).trim().toLowerCase()) ? "Never turns AC off by itself"
              : `Only after ${Number.isFinite(n) ? `${n} min` : String(t)} with nothing drawn from AC`, on);
    }
    if (s.connection_entity || s.ac_entity) {
      cell("Connection", b.reachable ? "Online" : "Offline", "", b.last_seen ? `Last update ${this._hm(T(b.last_seen))} · about every minute` : b.reachable ? "" : `Not reachable since ${this._hm(T(b.unreachable_since))}`);
    }
    return `<section><div class="sl">Battery <span class="est">— as the battery reports it</span></div><div class="grid g4">${cells.join("")}</div>
      <div class="band" style="border-top:0"><div class="row"><div class="grow small">Only readings you picked in Settings › Devices are shown. The battery’s own settings are read here, never changed.</div><button class="btn sm quiet" data-act="devices">Devices</button></div></div></section>`;
  }

  /** Today's outages from History (the open one up to now), asked again as the day goes on. */
  _todayOff(d) {
    const today = this._today();
    const msg = { type: `${BP}/history`, start: today, end: today, group: "day" };
    const ans = this._need("today", msg, true, `${today}|${d.counts?.outages_today}|${d.grid?.state}`);
    const out = (ans?.data?.outages || []).filter((o) => o.kind !== "no_cut").map((o) => [T(o.started), T(o.ended), false]);
    if (d.grid?.outage) out.push([T(d.grid.outage_since), Date.now() / 1000, true]);
    return out.sort((a, b) => a[0] - b[0]);
  }

  _days(d) {
    const now = Date.now() / 1000;
    const [t0, t1] = this._dayBounds(now);
    const [m0, m1] = [t1, this._dayBounds(t1 + 3600)[1]];
    const offs = this._todayOff(d);
    const pct = (t, a, b) => Math.max(0, Math.min(100, ((t - a) / (b - a)) * 100));
    const span = (a, b, d0, d1) => `left:${pct(a, d0, d1).toFixed(2)}%;width:${(pct(b, d0, d1) - pct(a, d0, d1)).toFixed(2)}%`;
    const clip = (ws, d0, d1) => ws.map((w) => [Math.max(T(w.start), d0), Math.min(T(w.end), d1)]).filter(([a, b]) => b > a);
    const hmIn = (a, b, d1, open) => `${this._hm(a)}–${open ? "now" : this._end(b, d1)}`;
    const grid24 = [3, 6, 9, 12, 15, 18, 21].map((h) => `<i class="tl-grid" style="left:${((h / 24) * 100).toFixed(2)}%"></i>`).join("");
    const use = this._saved().use_schedule;
    const pT = clip(d.windows_today || [], t0, t1), pM = clip(d.windows_tomorrow || [], m0, m1);
    const oT = offs.map(([a, b, open]) => [Math.max(a, t0), Math.min(b, t1), open]).filter(([a, b]) => b > a);
    const planned = (ps, d1) => (ps.length ? `Planned ${ps.map(([a, b]) => hmIn(a, b, d1)).join(", ")}` : use ? "Nothing planned" : "The schedule is not used");
    const updated = T(d.schedule?.updated_at);
    const days = [
      { name: "Today", date: this._dayName(now), plan: pT, off: oT, now: true, d0: t0, d1: t1,
        text: `${planned(pT, t1)} · ${oT.length ? `power was off ${oT.map(([a, b, open]) => hmIn(a, b, t1, open)).join(", ")}` : "the power stayed on"}`,
        aria: `Today: planned ${pT.map(([a, b]) => hmIn(a, b, t1)).join(", ") || "nothing"}; power off ${oT.map(([a, b, open]) => hmIn(a, b, t1, open)).join(", ") || "never"}` },
      { name: "Tomorrow", date: this._dayName(m0 + 3600), plan: pM, off: [], now: false, d0: m0, d1: m1,
        text: pM.length ? `${planned(pM, m1)}${updated ? ` · published ${this._hm(updated)}` : ""}` : planned(pM, m1),
        aria: `Tomorrow: planned ${pM.map(([a, b]) => hmIn(a, b, m1)).join(", ") || "nothing"}` },
    ];
    // Each block: its times above it (planned) or under it (power off), and a details box on tap or hover.
    const pick = this._s.tlPick;
    const side = (a, b, d0, d1) => { const c = (pct(a, d0, d1) + pct(b, d0, d1)) / 2; return c < 35 ? " l" : c > 65 ? " r" : ""; };
    const block = (cls, key, a, b, x, label, pop) => `<div class="${cls} tl-hit${pick === key ? " picked" : ""}" style="${span(a, b, x.d0, x.d1)}" data-act="tl-pick" data-v="${key}" role="button" tabindex="0" aria-label="${esc(pop)}"><span class="tl-pop${side(a, b, x.d0, x.d1)}">${esc(pop)}</span></div>`;
    // A label is centred over its block, kept inside the bar, and may be wider than the block; it hides
    // (by a container query) only where the bar is too narrow to keep it clear of its neighbours.
    const labs = (items, x) => {
      const cs = items.map(([a, b]) => (pct(a, x.d0, x.d1) + pct(b, x.d0, x.d1)) / 200);
      const ext = (c, w) => { const l = Math.max(0, Math.min(c * w - TL_LW / 2, w - TL_LW)); return [l, l + TL_LW]; };
      return items.map(([, , text], i) => {
        let need = 0;
        for (let w = TL_MAX; w >= TL_MIN && !need; w -= TL_STEP) {
          const [l, r] = ext(cs[i], w);
          if ([i - 1, i + 1].some((j) => j >= 0 && j < cs.length && (([l2, r2]) => l < r2 + 6 && l2 < r + 6)(ext(cs[j], w)))) need = w + TL_STEP;
        }
        const c = (cs[i] * 100).toFixed(2);
        return `<span class="tl-lab${need ? ` hw-${need}` : ""}" style="left:clamp(0px,calc(${c}cqw - ${TL_LW / 2}px),calc(100cqw - ${TL_LW}px))">${esc(text)}</span>`;
      }).join("");
    };
    const rows = days.map((x, r) => {
      const plans = x.plan.map(([a, b], i) => block("tl-plan", `${r}p${i}`, a, b, x,
        hmIn(a, b, x.d1), `Planned ${hmIn(a, b, x.d1)} · ${dur((b - a) / 60)}`)).join("");
      const offs = x.off.map(([a, b, open], i) => {
        const under = x.plan.find(([p0, p1]) => p0 < b && p1 > a);
        const pop = open ? `Power off since ${this._hm(a)} · ${dur((b - a) / 60)} so far`
          : `Power was off ${hmIn(a, b, x.d1)} · ${dur((b - a) / 60)}${under ? `, planned ${hmIn(under[0], under[1], x.d1)}` : ""}`;
        return block("tl-off", `${r}o${i}`, a, b, x, "", pop);
      }).join("");
      const planLabs = labs(x.plan.map(([a, b]) => [a, b, hmIn(a, b, x.d1)]), x);
      const offLabs = labs(x.off.map(([a, b, open]) => [a, b, hmIn(a, b, x.d1, open)]), x);
      return `<div class="tl-row"><div class="tl-day">${x.name}<small>${esc(x.date)}</small></div>
      <div class="tl-bar${x.now ? " has-now" : ""}${offLabs ? " has-off" : ""}" role="group" aria-label="${esc(x.aria)}" data-d0="${x.d0}" data-d1="${x.d1}">${grid24}<div class="tl-labs" aria-hidden="true">${planLabs}</div>${plans}${offs}${
        offLabs ? `<div class="tl-labs off" aria-hidden="true">${offLabs}</div>` : ""}${
        x.now ? `<div class="tl-now" style="left:${pct(now, x.d0, x.d1).toFixed(2)}%"><span>now ${this._hm(now)}</span></div>` : ""}</div>
      <div class="tl-txt">${esc(x.text)}</div></div>`;
    }).join("");
    return `<section><div class="sl">Today and tomorrow <span class="est">— planned by the schedule, and when the power was really off</span></div><div class="band"><div class="tl">${rows}
      <div class="tl-ax"><span>00</span><span class="m" style="left:12.5%">03</span><span style="left:25%">06</span><span class="m" style="left:37.5%">09</span><span style="left:50%">12</span><span class="m" style="left:62.5%">15</span><span style="left:75%">18</span><span class="m" style="left:87.5%">21</span><span style="left:100%">24</span></div></div>
      <div class="legend"><span><i class="sw box" style="border:2px solid var(--c-plan);background:transparent"></i>Planned outage</span><span><i class="sw box" style="background:var(--c-off)"></i>Power was off</span><span><i class="sw" style="width:2px;height:12px;background:var(--ink)"></i>Now</span></div></div></section>`;
  }

  _logSection(d) {
    const { html, hidden, more, empty } = this._logRows([...(d.log || [])].reverse(), 10);
    const foot = `${this._s.logAll ? "Everything today" : `${plural(hidden, "routine entry", "routine entries")} left out: schedule reads and fired events`}${more ? ` · ${more} earlier in History` : ""}`;
    return `<section><div class="sl withseg">Today <span class="est">— what happened and why</span>${this._logSeg()}</div><div class="band">${
      empty ? `<div class="row"><div class="grow small">Nothing has happened yet today.</div></div>` : html}
      <div class="dw-foot"><div class="grow">${esc(foot)}</div><button class="btn sm" data-act="log-hist">Whole day in History</button></div></div></section>`;
  }

  _logSeg() {
    const all = !!this._s.logAll;
    return `<div class="seg log-seg" role="group" aria-label="Which entries"><button class="${all ? "" : "on"}" aria-pressed="${!all}" data-act="log-mode" data-v="key">What mattered</button><button class="${all ? "on" : ""}" aria-pressed="${all}" data-act="log-mode" data-v="all">Everything</button></div>`;
  }

  /** Log rows, newest first: routine entries left out unless Everything, runs of the same thing folded.
   *  cap: at most this many lines (a fold is one), or 0 for all. */
  _logRows(entries, cap = 0) {
    const all = !!this._s.logAll, open = this._s.logOpen || (this._s.logOpen = new Set());
    const routine = (e) => e.kind === "Event" || /^Schedule read\b/.test(e.text);
    const shown = all ? entries : entries.filter((e) => !routine(e));
    const hidden = entries.length - shown.length;
    // a run: 4+ entries in a row of one kind, only two different texts between them
    const items = [];
    for (let i = 0; i < shown.length;) {
      let j = i + 1;
      const texts = new Set([shown[i].text]);
      while (j < shown.length && shown[j].kind === shown[i].kind && (texts.has(shown[j].text) || texts.size < 2)) { texts.add(shown[j].text); j++; }
      if (j - i >= 4 && texts.size <= 2) { items.push({ run: shown.slice(i, j) }); i = j; } else { items.push({ e: shown[i] }); i++; }
    }
    const row = (e, cls = "") => `<div class="row log${cls}"><span class="time">${this._hm(T(e.at))}</span><div class="grow"><div>${esc(e.text)}</div>${e.why ? `<div class="sub">${esc(e.why)}</div>` : ""}</div><span class="small src">${esc(e.kind)}</span></div>`;
    const lines = (cap ? items.slice(0, cap) : items).map((it) => {
      if (it.e) return row(it.e);
      const r = it.run, newest = r[0], oldest = r[r.length - 1], key = `${oldest.kind}|${oldest.at}`, isOpen = open.has(key);
      const starts = r.filter((e) => /^Charging started/.test(e.text)).length;
      const title = oldest.kind === "Charging" && starts && starts < r.length ? `Charging started and stopped ${starts} times` : `${newest.text} · ${r.length} times`;
      const why = `${this._hm(T(oldest.at))}–${this._hm(T(newest.at))}${oldest.why ? ` · ${oldest.why}` : ""}`;
      return `<div class="row log"><span class="time">${this._hm(T(oldest.at))}</span><div class="grow"><div>${esc(title)}</div><div class="sub">${esc(why)}</div><div class="grp"><button class="btn sm" data-act="log-open" data-v="${esc(key)}" aria-expanded="${isOpen}">${isOpen ? "Hide each" : "Show each"}</button></div></div><span class="small src">${esc(oldest.kind)}</span></div>${
        isOpen ? r.map((e) => row(e, " each")).join("") : ""}`;
    }).join("");
    return { html: lines, hidden, more: cap ? Math.max(0, items.length - cap) : 0, empty: !items.length };
  }

  /** History › What happened: the period's log, a heading per day, nothing trimmed. */
  _logHistory(h) {
    const entries = [...(h.log || [])].reverse();
    const days = [];
    for (const e of entries) {
      const day = PeriodKit.dayIn(T(e.at), this._tz());
      if (!days.length || days[days.length - 1][0] !== day) days.push([day, []]);
      days[days.length - 1][1].push(e);
    }
    let hidden = 0;
    const body = days.map(([day, es]) => {
      const r = this._logRows(es);
      hidden += r.hidden;
      const [y, m, dd] = day.split("-").map(Number);
      const name = new Date(Date.UTC(y, m - 1, dd)).toLocaleDateString("en-GB", { weekday: "long", timeZone: "UTC" });
      return r.empty ? "" : `<div class="log-day">${name}, ${dd} ${MONTHS[m - 1]}</div>${r.html}`;
    }).join("");
    const foot = this._s.logAll ? "Everything for this period" : `${plural(hidden, "routine entry", "routine entries")} left out: schedule reads and fired events`;
    return `<section><div class="sl withseg">What happened <span class="est">— and why, newest first</span>${this._logSeg()}</div><div class="band">${
      body || `<div class="row"><div class="grow small">Nothing in this period.</div></div>`}<div class="dw-foot"><div class="grow">${esc(foot)}</div></div></div></section>`;
  }

  _diagnostics(d) {
    const s = this._saved(), sch = d.schedule || {}, b = d.battery || {}, now = Date.now() / 1000;
    const rows = [];
    const row = (title, sub, when) => rows.push(`<div class="row tall"><div class="grow"><div>${esc(title)}</div><div class="sub">${esc(sub)}</div></div><span class="small">${esc(when)}</span></div>`);
    const nT = (d.windows_today || []).length, nM = (d.windows_tomorrow || []).length;
    const house = `${sch.rows_found ?? 0} rows for ${s.street || "the street"}${this._queues() ? ` · house ${s.house || "—"} in queue ${this._queues()}` : ` · house ${s.house || "—"} not found`}`;
    if (!s.use_schedule) row("Schedule read", "The outage schedule is not used", "");
    else if (sch.ok === false) row("Schedule read · failed", `${sch.error || "energy.volyn.ua didn’t answer"}${sch.last_good_at ? ` · last good read ${this._hm(T(sch.last_good_at))}: ${house}` : ""}`, sch.fetched_at ? `next ${this._hm(T(sch.fetched_at) + (s.refresh_min ?? 30) * 60)}` : "");
    else if (sch.ok) row("Schedule read", `energy.volyn.ua answered${sch.via === "flaresolverr" ? " through FlareSolverr (the site asks for a browser check)" : ""} · ${house} · today ${plural(nT, "outage", "outages")}, tomorrow ${nM}`, this._hm(T(sch.fetched_at)));
    else row("Schedule read", this._address() ? "Not read yet" : "No address yet", "");
    const bat = this._lastLog(/^(Battery AC turned (on|off)|Couldn’t turn AC)/);
    row("Last command to the battery", bat ? `${/^Couldn/.test(bat.text) ? bat.text : `AC ${/turned on/.test(bat.text) ? "on" : "off"} · the battery confirmed it`}${bat.why ? ` · ${bat.why}` : ""}` : "None today", bat ? this._hm(T(bat.at)) : "");
    const chg = this._lastLog(/^(Charging (started|stopped)|Couldn’t turn the charger outlet)/);
    row("Last command to the charger outlet", chg ? (/^Couldn/.test(chg.text) ? `${chg.text} · ${chg.why || ""}` : `${/started/.test(chg.text) ? "On" : "Off"} · confirmed by the outlet`) : s.charger_entity ? "None today" : "No charger outlet picked", chg ? this._hm(T(chg.at)) : "");
    for (const [key, title] of [["grid_entity", "Grid plug"], ["grid_voltage_entity", "Grid voltage"], ["reference_entity", "Reference"]]) {
      if (!s[key]) { if (key === "grid_entity") row(title, "Not picked · Settings › Devices", ""); continue; }
      const st = this._state(s[key]);
      const ok = st && !["unavailable", "unknown"].includes(st.state);
      row(title, reachOnly(key, s[key]) ? `${s[key]} · ${reach(st)}` : key === "grid_entity" ? `${s[key]} · ${reading(st)}` : `${s[key]} · ${st ? st.state : "missing"} · ${ok ? "reporting" : "not reporting"}`, st?.last_changed ? `changed ${this._when(Date.parse(st.last_changed) / 1000)}` : "");
    }
    row("Battery connection", b.reachable ? "Online · updates about every minute" : `Offline${b.connection ? ` · ${b.connection}` : ""} · since ${this._hm(T(b.unreachable_since))}`, b.last_seen ? `last ${this._hm(T(b.last_seen))}` : "");
    const ev = this._lastLog(/^backup_power_restored fired/);
    row("backup_power_restored", ev ? `Last fired ${this._hm(T(ev.at))} · ${ev.why || ""}` : "Not fired today", ev ? "today" : "");
    for (const line of d.diagnostics?.lines || []) row("Home Assistant", line, d.diagnostics.started_at ? `started ${this._when(T(d.diagnostics.started_at))}` : "");
    return `<section><div class="sl">Diagnostics <span class="est">— what the module last read and sent</span></div><div class="band">${rows.join("")}</div></section>`;
  }

  // ---- answers asked for once, kept under the question (History, today's outages) ---------------

  _need(slot, msg, roll = false, extra = "") {
    const key = JSON.stringify(msg) + extra;
    const box = ((this._asked ||= {})[slot] ||= { answers: new Map(), pending: new Set(), at: new Map() });
    const ans = box.answers.get(key) || null;
    const stale = ans && roll && Date.now() - (box.at.get(key) || 0) > 300000;
    if ((!ans || stale) && !box.pending.has(key) && this._hass) this._askWS(box, key, msg);
    return ans || (extra ? [...box.answers.values()].pop() || null : null);
  }

  async _askWS(box, key, msg) {
    box.pending.add(key);
    try {
      const data = await this._hass.callWS(msg);
      box.answers.delete(key);
      box.answers.set(key, { data });
    } catch (err) {
      if (!box.answers.get(key)?.data) box.answers.set(key, { error: errText(err) });
    }
    box.at.set(key, Date.now());
    box.pending.delete(key);
    while (box.answers.size > 8) { const k = box.answers.keys().next().value; box.answers.delete(k); box.at.delete(k); }
    this._render();
  }

  // ---- History --------------------------------------------------------
  // One period for the whole tab, the Period picker kit's; a comparison, when picked, is the same
  // question asked for the other days, shown as "was" beside each figure.

  _pkCfg() {
    return { presets: ["today", "yesterday", "last7", "last30", "month", "lastmonth", "custom"], initial: "last7",
      compare: ["previous", "lastyear", "custom", "none"],
      onChange: () => { for (const k of ["ob", "batt"]) this._ck.reset(k); this._render(); } };
  }

  _hxMsgs() {
    const sel = this._pk.sel("hx", this._pkCfg());
    const days = sel.days || [this._today(), this._today()];
    const msg = { type: `${BP}/history`, start: days[0], end: days[1], group: this._s.group };
    const cmp = sel.cmp.days ? { ...msg, start: sel.cmp.days[0], end: sel.cmp.days[1] } : null;
    return { sel, msg, cmp, roll: days[1] >= this._today() };
  }

  _historyTab() {
    const { sel, msg, cmp, roll } = this._hxMsgs();
    const toolbar = `<div class="toolbar">${this._pk.bar("hx", this._pkCfg())}</div>`;
    const ha = this._need("hist", msg, roll);
    const ca = cmp ? this._need("cmp", cmp) : null;
    if (!ha) return `<main>${toolbar}<div class="empty">Loading history…</div></main>`;
    if (ha.error) return `<main>${toolbar}<div class="band"><div class="empty">${esc(ha.error)}</div></div></main>`;
    const h = ha.data, c = ca?.data || null;
    const label = c ? sel.cmp.label : "";
    const name = sel.preset === "custom" ? "" : PeriodKit.PRESETS[sel.preset]?.[0] || "";
    const sec = [];
    sec.push(`<section><div class="sl">${esc(name || sel.label)}${name ? ` <span class="est">— ${esc(sel.label)}</span>` : ""}${label ? ` <span class="est">· was: ${esc(label)}</span>` : ""}</div>
      <div class="grid g4">${this._kpis(h, c, sel)}</div>
      <div class="small kpinote">When the battery’s AC was off during an outage, Home Assistant was off too. Those outages are worked out from when Home Assistant stopped and started again, so their times are to the minute at best.</div></section>`);
    sec.push(`<section><div class="sl">Hours without power <span class="est">— per ${this._s.group}</span></div><div class="band">${this._obChart(h, c, label)}</div></section>`);
    sec.push(`<section><div class="sl">Battery <span class="est">— level, with outages shaded</span></div><div class="band">${this._battChart(h, c, label)}</div></section>`);
    sec.push(this._outageList(h));
    sec.push(this._logHistory(h));
    return `<main>${toolbar}${sec.join("")}</main>`;
  }

  _kpis(h, c, sel) {
    const k = h.kpis, b = c?.kpis, s = this._saved();
    const was = (v) => (b ? ` · was ${v}` : "");
    const ndays = sel.days ? PeriodKit.daysIn(...sel.days) : 1;
    const tiles = [];
    const tile = (label, value, unit, note) => tiles.push(`<div class="cell"><span class="lbl">${esc(label)}</span><span class="read">${esc(value)}<span class="unit">${esc(unit)}</span></span><span class="small">${esc(note)}</span></div>`);
    tile("Outages", String(k.outages.count), "", `${k.outages.planned} planned · ${k.outages.unplanned} unplanned${was(b?.outages.count)}`);
    tile("Without power", hmin(k.total_minutes), "min", `${k.per_day_min != null ? `About ${hmin(k.per_day_min)} min a day` : `Over ${plural(ndays, "day", "days")}`}${was(b ? `${hmin(b.total_minutes)} min` : "")}`);
    tile("Planned, didn’t come", String(k.no_cut.count), "", k.no_cut.dates.length ? [...k.no_cut.dates].reverse().map((t) => `${this._dm(T(t))} ${this._hm(T(t))}`).join(" · ") : `Every planned outage came${was(b?.no_cut.count)}`);
    tile("Longest", k.longest ? hmin(k.longest.minutes) : "—", k.longest ? "min" : "", k.longest ? `${this._dm(T(k.longest.started))} ${this._hm(T(k.longest.started))}–${this._hm(T(k.longest.ended))}` : "No outages");
    const a = k.ac_kept_on;
    tile("AC kept on", a ? String(a.kept) : "—", a ? `of ${a.total}` : "", a ? `${a.off_no_answer} off by no answer · ${a.off_by_you} by you${a.not_asked ? ` · ${a.not_asked} not asked` : ""} · ${a.already_off} already off` : "No outages");
    tile("From the battery", k.from_battery_kwh == null ? "—" : num(k.from_battery_kwh, 1), k.from_battery_kwh == null ? "" : "kWh",
      k.from_battery_kwh != null ? `During outages${was(b?.from_battery_kwh != null ? num(b.from_battery_kwh, 1) : "—")}` : s.power_out_entity ? "No outages" : "Pick the battery output power in Devices");
    const ch = k.charged;
    tile("Charged", ch?.kwh != null ? num(ch.kwh, 1) : ch ? String(ch.count) : "—", ch?.kwh != null ? "kWh" : ch ? "" : "",
      ch ? `${plural(ch.count, "charge", "charges")} · ${ch.after_outage} after outages, ${plural(ch.top_up, "top-up", "top-ups")}${ch.level ? `, ${ch.level} by level` : ""}` : "Pick the charger outlet in Devices");
    const off = k.planned_vs_real_start_min;
    tile("Planned vs real start", off == null ? "—" : `${off > 0 ? "+" : off < 0 ? "−" : ""}${num(Math.abs(off))}`, off == null ? "" : "min",
      off == null ? "No planned outage came" : off > 0 ? "The power went later than planned, on average" : off < 0 ? "The power went earlier than planned, on average" : "The power went as planned, on average");
    return tiles.join("");
  }

  /** Hours without power per day (week, month), planned and unplanned stacked; ◇ where a planned outage didn't come. */
  _obChart(h, c, label) {
    const tz = this._tz(), now = Date.now() / 1000;
    const end = T(h.range[1]);
    const B = h.bars.map((x, i) => {
      const t0 = T(x.start), t1 = i + 1 < h.bars.length ? T(h.bars[i + 1].start) : end;
      const cw = c?.bars?.[i];
      return { t0, t1, t: (t0 + t1) / 2, p: x.planned_min, u: x.unplanned_min, miss: x.no_cut, was: cw ? cw.planned_min + cw.unplanned_min : null, wasT: cw ? T(cw.start) : null };
    });
    if (!B.length) return `<div class="empty">No days in this period.</div>`;
    const group = h.group;
    const unit = group === "day" ? 86400 : null;
    const start = B[0].t0, stop = B[B.length - 1].t1;
    const inWin = (w) => B.filter((x) => x.t >= w.t0 && x.t <= w.t1);
    const pick = (t, w) => { const l = inWin(w); return l.reduce((a, x) => (Math.abs(x.t - t) < Math.abs(a.t - t) ? x : a), l[l.length - 1] || B[B.length - 1]); };
    const name = (x, short) => {
      const iso = PeriodKit.dayIn(x.t0 + 3600, tz), dd = dOf(iso);
      if (group === "month") return short ? MONTHS[dd.getMonth()] : PeriodKit.monthName(iso, true);
      if (group === "week") return short ? `${dd.getDate()} ${MONTHS[dd.getMonth()]}` : `Week of ${dd.getDate()} ${MONTHS[dd.getMonth()]}`;
      return short ? `${DAYS[dd.getDay()]} ${dd.getDate()}` : dayLabel(dd);
    };
    const realIn = (w) => (h.outages || []).filter((o) => o.kind !== "no_cut" && T(o.started) >= w.t0 && T(o.started) < w.t1);
    const missIn = (w) => inWin(w).reduce((a, x) => a + x.miss, 0);
    const hrs = (m) => (m ? dur(m) : "none");
    const seg = `<div class="seg" role="group" aria-label="Group by">${[["day", "Day"], ["week", "Week"], ["month", "Month"]].map(([k, l]) =>
      `<button class="${group === k ? "on" : ""}" aria-pressed="${group === k}" data-act="group" data-v="${k}">${l}</button>`).join("")}</div>`;
    return this._ck.html("ob", {
      start, end: stop, unit, min: unit ? Math.min(2 * 86400, stop - start) : stop - start, controls: seg,
      summary: (w) => {
        const W = inWin(w), shownP = !w.hidden.has("p"), shownU = !w.hidden.has("u");
        const total = W.reduce((a, x) => a + (shownP ? x.p : 0) + (shownU ? x.u : 0), 0);
        const n = realIn(w).length, m = missIn(w);
        const first = total ? `${hmin(total)} min without power in ${plural(n, "outage", "outages")}.` : "No time without power here.";
        return `${first}${m ? ` ${m <= 10 ? NUMWORD[m] : m} planned ${m === 1 ? "outage" : "outages"} didn’t come.` : ""}`;
      },
      latest: "",
      readout: (t, w) => {
        const x = pick(t, w);
        const vals = [];
        if (!w.hidden.has("p")) vals.push({ k: "Planned", v: hrs(x.p), swc: "sw box", sw: "background:var(--c-plan)" });
        if (!w.hidden.has("u")) vals.push({ k: "Unplanned", v: hrs(x.u), swc: "sw box", sw: "background:var(--c-off)" });
        if (x.was != null) vals.push({ k: "All", v: hrs(x.p + x.u), was: hrs(x.was) });
        const tail = [x.miss ? `${x.miss === 1 ? "A planned outage" : `${x.miss} planned outages`} didn’t come` : "", x.wasT ? `was = ${name({ t0: x.wasT }, false)}` : ""].filter(Boolean).join(" · ");
        return { t: x.t, time: `${name(x, false)}${x.t0 <= now && now < x.t1 ? " · so far" : ""}`, vals, tail };
      },
      snaps: (w) => inWin(w).map((x) => x.t),
      snapLabel: (t) => name(pick(t, { t0: start, t1: stop }), false),
      axis: (w) => {
        const W = inWin(w), every = Math.max(1, Math.ceil(W.length / 10));
        return W.map((x, i) => ((W.length - 1 - i) % every ? "" : `<span style="left:${(w.f(x.t) * 100).toFixed(2)}%;transform:translateX(-50%)">${esc(name(x, true))}</span>`)).join("");
      },
      panels: (w) => {
        const W = inWin(w), H = 170;
        const showP = !w.hidden.has("p"), showU = !w.hidden.has("u");
        const tot = (x) => (showP ? x.p : 0) + (showU ? x.u : 0);
        const top = Math.max(6, Math.ceil(Math.max(0, ...W.map((x) => Math.max(tot(x), x.was || 0))) / 60 / 2) * 2);
        const px = (m) => (m / 60 / top) * H;
        const slot = ((W[0] ? W[0].t1 - W[0].t0 : 86400) / w.span) * 100;
        const lbl = W.length <= 16;
        const bars = W.map((x) => {
          const left = (w.f(x.t) * 100).toFixed(2);
          const width = `width:min(30px,${(slot * 0.56).toFixed(2)}%)`;
          const pp = showP ? px(x.p) : 0, uu = showU ? px(x.u) : 0;
          const at = x.t === w.at ? " at" : "";
          return `<div class="ob-col${at}" style="left:${left}%;${width}">${pp ? `<div class="p" style="height:${pp.toFixed(1)}px"></div>` : ""}${uu ? `<div class="u" style="height:${uu.toFixed(1)}px"></div>` : ""}</div>${
            lbl && tot(x) ? `<span class="ob-val" style="left:${left}%;bottom:${(pp + uu + 4).toFixed(1)}px">${hmin(tot(x))}</span>` : ""}${
            x.was != null ? `<i class="ob-was" style="left:${left}%;${width};bottom:${px(x.was).toFixed(1)}px"></i>` : ""}${
            x.miss ? `<i class="ob-miss" style="left:${left}%" title="A planned outage didn’t come"></i>` : ""}`;
        }).join("");
        const ticks = [top, top / 2, 0].map((v) => ({ v, y: H - (v / top) * H, top: `${(((H - (v / top) * H) / H) * 100).toFixed(2)}%` }));
        const empty = !W.some((x) => tot(x) || x.miss) ? `<div class="ck-empty">${showP || showU ? "The power didn’t go out in this period." : "Both are hidden. Turn one on below."}</div>` : "";
        return `<div class="ck-p obp" style="height:${H}px" role="img" aria-label="${esc(`Hours without power: ${W.map((x) => `${name(x, true)} ${hmin(x.p + x.u)}`).join(", ")}`)}">${ChartKit.ylabs(ticks, (v) => (v ? `${v} h` : "0"))}
          <svg viewBox="0 0 1000 ${H}" preserveAspectRatio="none" aria-hidden="true">${ChartKit.grid(ticks)}</svg>${bars}${empty}</div>`;
      },
      legend: [{ id: "p", label: "Planned", swc: "sw box", sw: "background:var(--c-plan)" }, { id: "u", label: "Unplanned", swc: "sw box", sw: "background:var(--c-off)" }],
      extras: `<span class="lgk"><i class="sw box" style="border:2px solid var(--c-plan);transform:rotate(45deg);width:9px;height:9px"></i>Planned, but the power stayed on</span>${
        label ? `<span class="lgk"><i class="sw" style="border-top:2px dashed var(--muted);height:0"></i>${esc(label)}</span>` : ""}`,
    });
  }

  /** The battery's level, outages shaded and the charging levels dashed; the compared days as a faint line. */
  _battChart(h, c, label) {
    const s = this._saved(), now = Date.now() / 1000;
    const L = h.battery?.level;
    if (L == null) return `<div class="empty">Pick the battery level in Settings › Devices to see it here.</div>`;
    const start = T(h.range[0]), end = Math.min(T(h.range[1]), Math.floor(now / 60) * 60);
    if (end <= start) return `<div class="empty">This period hasn’t started yet.</div>`;
    const spans = (h.battery.grid_off || []).map((o) => [T(o.start), T(o.end), o.ac_kept_on]);
    const shift = c ? T(h.range[0]) - T(c.range[0]) : 0;
    const was = c?.battery?.level ? c.battery.level.map(([t, v]) => [t + shift, v]) : null;
    const lo = s.charge_start_below ?? 88, hi = s.charge_stop_at ?? 95;
    const H = 180, y = (v) => H - (Math.max(0, Math.min(100, v)) / 100) * H;
    return this._ck.html("batt", {
      start, end, min: Math.min(3 * 3600, end - start), cls: "lim",
      summary: () => `Charges between ${lo} % and ${hi} %.`,
      latest: " · latest", hint: "Tap the chart to read a moment",
      readout: (t, w) => {
        const p = ChartKit.at(L, t, w.span / 40);
        const at = p ? p[0] : t;
        const before = ChartKit.at(L, at - 3600, 5400);
        const sp = spans.find(([a, b]) => at >= a && at <= b);
        const what = sp ? (sp[2] ? "Power out · the battery ran the house" : "Power out · AC was off") : p && before && p[1] > before[1] + 1 ? "Charging" : "Grid on · waiting";
        const wp = was ? ChartKit.at(was, at, w.span / 40) : null;
        return { t: at, time: BackupPowerPage._at(at, this._tz()), vals: w.hidden.has("lvl") ? [] : [{ k: "Battery", v: p ? `${Math.round(p[1])} %` : "—", was: was ? (wp ? `${Math.round(wp[1])} %` : "—") : null, swc: "sw", sw: "background:var(--c-batt)" }],
          tail: `${p ? what : "No reading here"}${was ? ` · was = ${BackupPowerPage._at(at - shift, this._tz())}` : ""}` };
      },
      snapLabel: (t) => BackupPowerPage._at(t, this._tz()),
      panels: (w) => {
        const mid = [{ v: 50, y: y(50), top: "50%" }];
        const shade = w.hidden.has("spans") ? "" : `<g fill-opacity=".18">${ChartKit.spans(spans, w, H, "var(--c-off)")}</g>`;
        const lim = w.hidden.has("lim") ? "" : [hi, lo].map((v) => `<line x1="0" x2="1000" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" stroke="var(--muted)" stroke-width="1" stroke-dasharray="4 4" vector-effect="non-scaling-stroke"></line>`).join("");
        // The two labels sit 14 px apart at least, as the canvas has them.
        let yh = y(hi), yl = y(lo);
        if (yl - yh < 16) { const m = (yh + yl) / 2; yh = m - 8; yl = m + 8; }
        const labels = w.hidden.has("lim") ? "" : `<span class="ck-rl" style="top:${yh.toFixed(1)}px;color:var(--muted)">stop ${hi} %</span><span class="ck-rl" style="top:${yl.toFixed(1)}px;color:var(--muted)">start ${lo} %</span>`;
        const line = w.hidden.has("lvl") ? "" : `${was ? `<path d="${ChartKit.path(was, w, y)}" fill="none" stroke="var(--c-batt)" stroke-opacity=".35" stroke-width="1.25" vector-effect="non-scaling-stroke"></path>` : ""}<path d="${ChartKit.path(L, w, y)}" fill="none" stroke="var(--c-batt)" stroke-width="2" vector-effect="non-scaling-stroke"></path>`;
        const ticks = [{ v: 100, top: "0%" }, { v: 50, top: "50%" }, { v: 0, top: "100%" }];
        const empty = !L.length ? `<div class="ck-empty">No battery readings were recorded in this period.</div>` : "";
        return `<div class="ck-p" style="height:${H}px">${ChartKit.ylabs(ticks, (v) => (v ? String(v) : "0 %"))}
          <svg viewBox="0 0 1000 ${H}" preserveAspectRatio="none" aria-hidden="true">${shade}${ChartKit.grid(mid)}${lim}${line}</svg>${labels}${empty}</div>`;
      },
      legend: [{ id: "lvl", label: "Battery level", swc: "sw", sw: "background:var(--c-batt)" }, { id: "spans", label: "Outages", swc: "sw box", sw: "background:var(--c-off);opacity:.35" },
        { id: "lim", label: "Charging limits", swc: "sw dash", sw: "border-top-color:var(--muted)" }],
      extras: label ? `<span class="small lgk">faint line: ${esc(label.toLowerCase())}</span>` : "",
    });
  }

  /** "Wed 2 Dec · 14:00", in Home Assistant's time zone. */
  static _at(t, tz) { return `${dayLabel(dOf(PeriodKit.dayIn(t, tz)))} · ${PeriodKit.hmIn(t, tz)}`; }

  _outageList(h) {
    const s = this._saved();
    const ac = (o) => {
      if (o.ac_note) return o.ac_note;  // written by hand when a record was corrected afterwards
      const by = o.answered_by;
      if (o.kind === "no_cut") {
        if (o.decision === "keep") return by ? `Kept on · you, ${by}` : "Kept on · nobody answered";
        if (o.decision === "off") return by ? `Off · you, ${by}` : o.closed_at ? `Off at ${this._hm(T(o.closed_at))} · nobody answered` : "Off · nobody answered";
        return o.was_off ? "Was off" : "Off · the question was closed";
      }
      if (o.ac_kept_on) return by ? `Kept on · you, ${by}` : "Kept on · nobody answered";
      if (o.not_asked) return "Off · not asked, as set";
      if (o.decision === "off") return by ? `Off · you, ${by}` : `Off · nobody answered in ${s.keep_answer_min ?? 5} min`;
      return o.approximate ? "Was off · Home Assistant off too" : "Was off";
    };
    const rows = (h.outages || []).map((o) => {
      const [kind, cls] = KIND_PILL[o.kind] || KIND_PILL.unplanned;
      const a = T(o.started), b = T(o.ended);
      const used = o.kind === "no_cut" ? "0 %" : o.battery_used == null ? "—" : `${o.battery_used > 0 ? "−" : o.battery_used < 0 ? "+" : ""}${num(Math.abs(o.battery_used))} %`;
      return `<div class="ol"><span class="d">${this._dm(a)}</span><span class="t">${this._hm(a)}–${this._hm(b)}</span><span class="len">${o.minutes_out ? hmin(o.minutes_out) : "—"}</span><span class="${cls}">${kind}</span><span class="ac">${esc(ac(o))}</span><span class="r">${used}</span></div>`;
    }).join("");
    return `<section><div class="sl">Outages <span class="est">— newest first</span></div><div class="band">
      <div class="ol head"><span>When</span><span>Time</span><span>Length</span><span>Kind</span><span>Battery AC</span><span class="r">Battery</span></div>
      ${rows || `<div class="row"><div class="grow small">No outages in this period.</div></div>`}</div></section>`;
  }

  // ---- Settings -------------------------------------------------------

  /** Home Assistant's areas by name, after No area; a room typed before 0.5.4 stays listed until another is picked. */
  _areaOpts(cur) {
    const names = Object.values(this._hass?.areas || {}).map((a) => a.name).filter(Boolean).sort((a, b) => a.localeCompare(b));
    if (cur && !names.includes(cur)) names.unshift(cur);
    return [["", "No area"], ...names.map((n) => [n, n])];
  }

  /** What's drawing › Devices: devices on plain sockets of the battery line, added by hand. */
  _manualRows(d) {
    const list = d.manual_devices || [];
    const UNITS = [["w", "W"], ["kwh_month", "kWh a month"], ["kwh_year", "kWh a year"]];
    const MAX = { w: 3000, kwh_month: 2200, kwh_year: 26000 };
    const avg = (m) => { const v = Number(m.value) || 0; return Math.round(m.unit === "kwh_month" ? v * 1000 / 730 : m.unit === "kwh_year" ? v * 1000 / 8760 : v); };
    const rows = list.map((m, i) => `<div class="row tall mdev">
      <input class="inp" data-field="manual:${i}:name" value="${esc(m.name)}" placeholder="Name" aria-label="Device name">
      <div class="marea">${this._dd(`manual:${i}:area`, this._areaOpts(m.area), m.area || "", { aria: `${m.name || "Device"}, room` })}</div>
      ${this._num(`manual:${i}:value`, m.value, { step: 1, min: 0, max: MAX[m.unit] || 3000, unit: "", aria: `${m.name || "Device"}, ${m.unit === "w" ? "watts" : "energy"}` })}
      ${this._dd(`manual:${i}:unit`, UNITS, m.unit, { aria: `${m.name || "Device"}, unit` })}
      <span class="small">${m.unit === "w" ? "" : `≈${avg(m)} W`}</span>
      <button type="button" class="btn sm quiet" data-act="manual-rm" data-v="${i}" aria-label="Remove ${esc(m.name || "this device")}">Remove</button></div>`).join("");
    const none = list.length ? "" : `<div class="row"><div class="grow small">A fridge, routers, a camera: on the battery line but on no smart device. Give watts, or the energy from its label (a fridge’s sticker says kWh a year).</div></div>`;
    return `${none}${rows}<div class="row">${ferrHtml(this._fieldErrFor("manual_devices"))}<span class="grow"></span><button type="button" class="btn sm" data-act="manual-add">Add a device</button></div>`;
  }

  _num(field, value, { step = 1, min = null, max = null, unit = "", aria = "", nullable = false, placeholder = "" } = {}) {
    const shown = value == null ? "" : value;
    const input = `<input class="inp" type="number" inputmode="decimal" step="${step}"${min != null ? ` min="${min}"` : ""}${max != null ? ` max="${max}"` : ""} data-field="${esc(field)}"${nullable ? ' data-nullable="1"' : ""}${placeholder ? ` placeholder="${esc(placeholder)}"` : ""} value="${shown}" aria-label="${esc(aria)}">`;
    const err = this._fieldErrFor(field);
    return `<div class="inpu">${stepperHtml(input, { min, max, value: shown, err })}<span class="small">${esc(unit)}</span>${ferrHtml(err)}</div>`;
  }

  _field(label, control, hint = "", dim = false) {
    return `<div class="field${dim ? " dim" : ""}"><span class="fl">${esc(label)}</span>${control}${hint ? `<span class="hint">${esc(hint)}</span>` : ""}</div>`;
  }

  _tog(key, on, aria) {
    return `<button class="tog${on ? " on" : ""}" role="switch" aria-checked="${on}" aria-label="${esc(aria)}" data-act="toggle" data-v="${key}"><span class="track"></span>${on ? "On" : "Off"}</button>`;
  }

  /** Settings › Devices › Power line: asking the grid plug directly (quickcheck.py on the server). */
  _recheck(d) {
    const found = this._data?.reconnect_found, on = d.cloud_recheck !== false;
    return `<div class="row tall"><div class="grow"><div>Ask the battery’s cloud again when in doubt</div><div class="sub">When AC reads off by itself while an outage is waited for, and just before asking “Turn AC off?”, presses the battery integration’s Reconnect so its cloud sends fresh readings. At most once every 15 min.</div>
      <div class="qc-st"><span class="qc-dot${found ? " ok" : ""}"></span><span>${found ? `Uses ${esc(found)}` : "No Reconnect button found — pick Cloud reconnect in Battery details"}</span></div></div>${this._tog("cloud_recheck", on, "Ask the battery’s cloud again when in doubt")}</div>
      <div class="form">${this._field(on && found ? "Without a fresh reading, trust AC off after" : "Trust AC reading off by itself after", this._num("doubt_min", d.doubt_min, { min: 1, max: 60, unit: "min", aria: "Trust AC reading off by itself after, minutes" }), "Until then nothing is decided on it: a window taken off the schedule meanwhile still asks “Turn AC off?” if AC reads on again.")}</div>`;
  }

  _quickCheck(d) {
    const q = this._data?.quick_check || {}, on = d.quick_check !== false, ready = q.grid && q.reference;
    const missing = !d.reference_entity ? "Needs a Reference on Zigbee2MQTT"
      : !q.grid && !q.reference ? "Not available: neither the grid plug nor the reference is a Zigbee2MQTT device"
        : !q.grid ? "Not available: the grid plug isn’t a Zigbee2MQTT device" : "Not available: the reference isn’t a Zigbee2MQTT device";
    const tog = `<button class="tog${on ? " on" : ""}" role="switch" aria-checked="${on}" aria-label="Ask the grid plug directly" data-act="toggle" data-v="quick_check"${!ready && !on ? " disabled" : ""}><span class="track"></span>${on ? "On" : "Off"}</button>`;
    return `<div class="row tall"><div class="grow"><div>Ask the grid plug directly</div><div class="sub">A plug that loses power goes quiet, and Zigbee2MQTT notices only after a minute or more. While the battery’s AC is on, Backup power asks the grid plug and the reference for their state; the plug not answering twice while the reference does means the power is out. On top of the usual check, never instead of it.</div>
      <div class="qc-st"><span class="qc-dot${ready ? " ok" : ""}"></span><span>${ready ? "Ready: both are Zigbee2MQTT devices" : esc(missing)}</span></div></div>${tog}</div>
      <div class="form${on && ready ? "" : " dim"}">${this._field("Ask every", this._num("quick_every_s", d.quick_every_s, { step: 10, min: 10, max: 300, unit: "s", aria: "Ask every, seconds" }), "While the battery’s AC is on.")}</div>
      <div class="row tall${on && ready ? "" : " dim"}"><div class="grow"><div>Ask at once when the battery gives more than ${esc(String(d.quick_draw_w ?? 30))} W</div><div class="sub">${d.power_out_entity ? "With the grid on, the battery gives almost nothing; more than this usually means it just took over. Off: only the regular asks above." : "Needs Output power in Battery details."}</div></div>${this._tog("quick_on_draw", d.quick_on_draw !== false, "Ask at once when the battery gives more")}</div>
      <div class="form${on && ready && d.quick_on_draw !== false ? "" : " dim"}">${this._field("Battery output", this._num("quick_draw_w", d.quick_draw_w, { step: 10, min: 10, max: 500, unit: "W", aria: "Ask at once above, watts" }))}</div>`;
  }

  /** Settings › Charging: AC off and charging start together (owner, 8 Dec 2026). */
  _chargeWaitAc(d, chg) {
    const on = d.charge_wait_ac !== false, live = chg && d.manage_charging !== false, kept = d.charge_ac_kept || "anyway";
    const seg = `<div class="seg" role="group" data-field="charge_ac_kept" aria-label="If AC is kept on">${[["anyway", "Charge anyway"], ["wait", "Wait for AC off"]].map(([v, l]) =>
      `<button class="${kept === v ? "on" : ""}" aria-pressed="${kept === v}" data-act="set" data-v="charge_ac_kept|${v}">${l}</button>`).join("")}</div>${ferrHtml(this._fieldErrFor("charge_ac_kept"))}`;
    const hint = kept === "wait" ? "Charging starts only when AC goes off, however long that is: a battery kept on AC for hours doesn’t refill meanwhile."
      : "The battery refills while it feeds the reserve line: fine with an ATS. Charging starts once the grid is steady.";
    return `<div class="row tall${live ? "" : " dim"}"><div class="grow"><div>Start only once the battery’s AC is off</div><div class="sub">After an outage the grid is steady, AC goes off and charging starts at the same moment. If AC is still on then (a question about it is waiting, or someone kept it on), charging waits for AC to go off. Off: charging starts once the grid is steady, whatever AC is doing.</div></div>${this._tog("charge_wait_ac", on, "Start only once the battery’s AC is off")}</div>
      <div class="form${live && on ? "" : " dim"}">${this._field("If AC is kept on", seg, hint)}<div class="field"><span class="hint"><b>Kept on</b> means someone answered <b>Keep AC on</b> when the power came back, or turned AC on in its app or by hand. A question still waiting is not “kept on”: charging waits for its answer either way. Before a planned outage, AC on for it never holds the top-up back.</span></div></div>`;
  }

  _seg(key, value, aria) {
    return `<div class="seg" role="group" data-field="${key}" aria-label="${esc(aria)}">${[["off", "Turn AC off"], ["keep", "Keep AC on"]].map(([v, l]) =>
      `<button class="${value === v ? "on" : ""}" aria-pressed="${value === v}" data-act="set" data-v="${key}|${v}">${l}</button>`).join("")}</div>${ferrHtml(this._fieldErrFor(key))}`;
  }

  _settingsTab() {
    const d = this._draft;
    if (!d) return `<main><div class="empty">Loading settings…</div></main>`;
    const sec = [];
    const busy = this._s.busy === "find";
    // Outage schedule
    const f = this._found;
    const wl = (ws) => andList(ws.map((w) => this._win(w)));
    const found = !f ? "" : f.ok && f.queues?.length
      ? `<div class="found" role="status"><span class="status online">Found</span><span><b>${esc(`${f.rows?.[0]?.street || d.street} ${d.house} → ${f.queues.length > 1 ? "queues" : "queue"} ${f.queues.join(", ")}.`)}</b> ${esc(
        `${f.today.length ? `Today ${wl(f.today)}` : "Nothing today"} · ${f.tomorrow.length ? `tomorrow ${wl(f.tomorrow)}` : "nothing tomorrow"}.`)}</span></div>`
      : `<div class="found notfound" role="status"><span class="status waiting">Not found</span><span>${esc(f.ok ? `${d.street} ${d.house} isn’t in the schedule. Check the spelling as the company writes it.` : f.error || "The site didn’t answer.")}</span></div>`;
    sec.push(`<section><div class="sl">Outage schedule</div><div class="band">
      <div class="row tall"><div class="grow"><div>Use the outage schedule</div><div class="sub">Reads the planned outages for your address, turns the battery’s AC on before each one, and shows them on this page and on the panels. Off: only real outages are handled.</div></div>${this._tog("use_schedule", d.use_schedule, "Use the outage schedule")}</div>
      <div class="form${d.use_schedule ? "" : " dim"}">
        <div class="field"><label class="fl" for="bp-src" data-act="dd-focus">Power company</label>${this._dd("src", [["volynoblenergo", "Volynoblenergo · energy.volyn.ua"]], "volynoblenergo", { aria: "Power company", id: "bp-src" })}<span class="hint">The only one for now. It publishes today and tomorrow and updates every hour.</span></div>
        <div class="field"><label class="fl" for="bp-city">Town or village</label><input id="bp-city" class="inp" data-field="city" value="${esc(d.city)}"><span class="hint">Without “city” or “village”, as the company writes it.</span>${ferrHtml(this._fieldErrFor("city"))}</div>
        <div class="field"><label class="fl" for="bp-street">Street</label><input id="bp-street" class="inp" data-field="street" value="${esc(d.street)}"><span class="hint">Without “street” or “avenue”.</span>${ferrHtml(this._fieldErrFor("street"))}</div>
        <div class="field"><label class="fl" for="bp-house">House</label><input id="bp-house" class="inp" data-field="house" value="${esc(d.house)}">${ferrHtml(this._fieldErrFor("house"))}</div></div>
      <div class="row${d.use_schedule ? "" : " dim"}"><div class="grow small">Finds your queue on the company’s site. Your house can be listed more than once; every queue it is in counts.</div><button class="btn sm" data-act="find"${busy || !d.city || !d.street ? " disabled" : ""}>${busy ? "Looking…" : "Find my queue"}</button></div>
      ${found}
      <div class="form${d.use_schedule ? "" : " dim"}">${this._field("Check the schedule every", this._num("refresh_min", d.refresh_min, { min: 1, max: 240, unit: "min", aria: "Check the schedule every" }), "If the site doesn’t answer, the last schedule read is kept and a warning shows on Now.")}
        <div class="field"><label class="fl" for="bp-fs">FlareSolverr address</label><input id="bp-fs" class="inp" data-field="flaresolverr_url" placeholder="http://db21ed7f-flaresolverr:8191" value="${esc(d.flaresolverr_url || "")}" spellcheck="false" autocapitalize="off"><span class="hint">Optional. When the site asks for a browser check (Cloudflare, HTTP 403), the schedule is read through this FlareSolverr add-on instead. Its address is the add-on’s hostname and port 8191. Empty: the last schedule read is kept until the site answers again.</span>${ferrHtml(this._fieldErrFor("flaresolverr_url"))}</div></div>
      <div class="row tall${d.use_schedule ? "" : " dim"}"><div class="grow"><div>Check more often near a planned outage</div><div class="sub">Also 15, 10 and 5 min before it starts and 5, 10 and 15 min after — the company changes plans that late.</div></div>${this._tog("near_checks", d.near_checks !== false, "Check more often near a planned outage")}</div>
      <div class="form${d.use_schedule && d.near_checks !== false ? "" : " dim"}">${this._field("Taken off near its start: check every", this._num("near_removed_every_min", d.near_removed_every_min, { min: 1, max: 60, unit: "min until its old end", aria: "After an outage is taken off near its start, check every" }), "The company often puts a changed one back within the hour.")}</div></div></section>`);
    // Devices: compact rows in groups; Battery details folded unless opened (or a field there needs fixing)
    const devText = (key, text) => key === "grid_voltage_entity" ? text.replace("100 V", `${d.grid_voltage_threshold ?? 100} V`)
      : key === "health_entity" ? text.replace("80 %", `${d.battery_health_pct ?? 80} %`)
      : key === "battery_temp_entity" ? text.replace("0 °C", `${d.battery_cold_c ?? 0} °C`) : text;
    const devRow = ([key, name, pick, why, opt]) => {
      const cur = d[key];
      const open = this._s.pk === key;
      const info = this._s.openInfo === key;
      let panel = "";
      if (open) {
        const q = (this._s.pkq || "").toLowerCase();
        const list = (this._cands[key] || []).filter((o) => !q || `${o.name} ${o.entity_id}`.toLowerCase().includes(q)).slice(0, 80);
        panel = `<div class="picker"><input class="inp" type="search" data-pk-search="1" value="${esc(this._s.pkq || "")}" placeholder="Search entities…" autocomplete="off" aria-label="Search entities">
          <div class="pk-results">${list.length ? list.map((o) => `<button type="button" class="${o.entity_id === cur ? "on" : ""}" data-act="pk-pick" data-v="${key}|${esc(o.entity_id)}"><b>${esc(o.name)}</b><small>${esc(o.entity_id)}</small></button>`).join("")
            : `<div class="small" style="padding:10px 12px">Nothing of that kind${q ? " matches" : " in this house"}.</div>`}</div></div>`;
      }
      return `<div class="devw" data-field="${key}"><div class="drow"><span class="dn">${esc(name)}</span><span class="did">${esc(cur || "")}</span>`
        + `<span class="dv${cur ? "" : " np"}">${esc(cur ? (reachOnly(key, cur) ? reach(this._state(cur)) : reading(this._state(cur))) : "Not picked")}</span>`
        + `<span class="info-wrap"><button type="button" class="info" aria-label="About ${esc(name)}" aria-expanded="${info}" data-act="dev-info" data-v="${key}">i</button></span>`
        + (opt && cur ? `<button type="button" class="btn sm quiet xb" aria-label="Clear ${esc(name)}" data-act="pk-clear" data-v="${key}">✕</button>` : `<span class="slot"></span>`)
        + `<button type="button" class="btn sm quiet pkb" aria-expanded="${open}" data-act="pk-open" data-v="${key}">${cur ? "Change" : "Pick"}</button>`
        + (info ? `<div class="info-pop dpop" role="note"><b>${esc(name)}</b><div><span class="pl">Pick:</span>${esc(devText(key, pick))}</div><div><span class="pl">Why:</span>${esc(devText(key, why))}</div></div>` : "")
        + `</div>${ferrHtml(this._fieldErrFor(key))}${panel}</div>`;
    };
    const detOpen = this._detailsOpen();
    const picked = DEVICE_DETAILS.filter(([key]) => d[key]).length;
    sec.push(`<section id="devices"><div class="sl">Devices <span class="est">— works with any battery that has an AC output switch</span></div>${
      DEVICE_GROUPS.map(([title, rows]) => `<div class="dg-h">${esc(title)}</div><div class="band">${rows.map(devRow).join("")}${title === "Power line" ? this._quickCheck(d) : ""}</div>`).join("")}
      <div class="dg-h">Battery details</div><div class="band dd-band"><button type="button" class="dg-tog" aria-expanded="${detOpen}" data-act="dev-details"><span class="chev" aria-hidden="true">▸</span><span><b>Battery details</b><span class="est"> · ${picked} of ${DEVICE_DETAILS.length} picked · temperature, health, power, limits…</span></span></button>${
        detOpen ? DEVICE_DETAILS.map(devRow).join("") : ""}</div></section>`);
    // Before / when the power goes / when it doesn't come
    sec.push(`<section><div class="sl">Before a planned outage</div><div class="band"><div class="form">${this._field("Turn the battery’s AC on",
      this._num("lead_min", d.lead_min, { min: 1, max: 240, unit: "min before", aria: "Minutes before a planned outage" }), "While the grid is on, the house still runs from the grid; the battery only takes over when the power goes.")}</div>
      <div class="row tall"><div class="grow"><div>Restart the battery’s AC timer while waiting</div><div class="sub">With the grid on, AC carries nothing, so the battery’s own AC timeout can switch it off before the outage comes. This switches AC off and on again — only while the grid is on — so its timer starts over. Off: the timeout stays your backstop.</div></div>${this._tog("timer_reset", !!d.timer_reset, "Restart the battery’s AC timer while waiting")}</div>
      <div class="form${d.timer_reset ? "" : " dim"}">${this._field("Switch AC off and on again every", this._num("timer_reset_min", d.timer_reset_min, { step: 5, min: 5, max: 720, unit: "min", aria: "Switch AC off and on again every, minutes" }), "Shorter than the battery’s AC timeout.")}</div>
      ${this._recheck(d)}</div></section>`);
    // The three moments, one shape (owner, 8 Dec 2026): ask or not, after a time, wait for an answer, then.
    const askK = d.ask_keep !== false, askB = !!d.back_ask, askO = d.off_ask !== false;
    const waitHint = (on) => (on ? "" : "Only when asking is on.");
    sec.push(`<section><div class="sl">When the power goes <span class="dz-tag">Danger zone</span></div><div class="band dz">
      <div class="dz-warn">${DZ_ICON}<span>These decide what happens to Home Assistant when the power goes and nobody answers. During an outage it runs from the battery: AC off turns it off too, and only the battery’s own app or buttons can bring it back. Each change asks you to confirm first.</span></div>
      <div class="row tall"><div class="grow"><div>Ask whether to keep the battery’s AC on</div><div class="sub">${askK ? "Asks once the power has been out for the time below." : "Nobody is asked; what’s below applies once the power has been out for the time set."}</div></div>${this._tog("ask_keep", askK, "Ask whether to keep AC on")}</div>
      <div class="form">${this._field(askK ? "Ask after" : "Act after", this._num("keep_after_min", d.keep_after_min ?? 0, { min: 0, max: 60, unit: "min into the outage", aria: `${askK ? "Ask" : "Act"} after, minutes into the outage` }),
        askK ? "0: asks the moment the power goes." : "0: at once. Power back before this time: nothing is switched, AC stays as it is.")}${
        this._field("Wait for an answer", this._num("keep_answer_min", d.keep_answer_min, { min: 1, max: 240, unit: "min", aria: "Wait for an answer, power out" }), waitHint(askK), !askK)}${
        this._field(askK ? "If nobody answers" : "Then", this._seg("keep_answer", d.keep_answer, "If nobody answers, power out"), askK ? "If nobody answers within the wait." : "Turn AC off turns Home Assistant off too.")}</div></div></section>`);
    sec.push(`<section><div class="sl">When the power comes back</div><div class="band">
      <div class="row tall"><div class="grow"><div>Ask whether to turn the battery’s AC off</div><div class="sub">${askB ? "Only AC the module turned on for the outage, and never with another planned outage due within the hour." : "Nobody is asked; what’s below applies once the grid has been steady for the time set. Only AC the module turned on for the outage."}</div></div>${this._tog("back_ask", askB, "Ask whether to turn AC off when the power is back")}</div>
      <div class="form">${this._field(askB ? "Ask after" : "Act after", this._num("back_after_min", d.back_after_min ?? 5, { min: 1, max: 240, unit: "min of steady grid", aria: `${askB ? "Ask" : "Act"} after, minutes of steady grid` }), "Its own now; Charging’s steady grid only decides charging, which also waits for AC off.")}${
        this._field("Wait for an answer", this._num("back_answer_min", d.back_answer_min, { min: 1, max: 240, unit: "min", aria: "Wait for an answer, power back" }), waitHint(askB), !askB)}${
        this._field(askB ? "If nobody answers" : "Then", this._seg("back_answer", d.back_answer, "If nobody answers, power back"), "Home Assistant stays on either way: the grid is there.")}</div></div></section>`);
    sec.push(`<section><div class="sl">When a planned outage doesn’t come</div><div class="band">
      <div class="row tall"><div class="grow"><div>Ask whether to turn the battery’s AC off</div><div class="sub">${askO ? "The battery’s AC was turned on for a planned outage and the power is still on." : "Nobody is asked; what’s below applies once the planned start is this far behind."}</div></div>${this._tog("off_ask", askO, "Ask whether to turn AC off when a planned outage doesn’t come")}</div>
      <div class="form">${this._field(askO ? "Ask after" : "Act after", this._num("off_wait_min", d.off_wait_min, { min: 1, max: 240, unit: "min past the planned start", aria: `${askO ? "Ask" : "Act"} after, minutes past the planned start` }), "Home Assistant stays on either way: the grid is still there.")}${
        this._field("Wait for an answer", this._num("off_answer_min", d.off_answer_min, { min: 1, max: 240, unit: "min", aria: "Wait for an answer, outage didn’t come" }), waitHint(askO), !askO)}${
        this._field(askO ? "If nobody answers" : "Then", this._seg("off_answer", d.off_answer, "If nobody answers, outage didn’t come"), askO ? "If nobody answers within the wait." : "Keep AC on: it stays on until you turn it off or the battery’s own timeout does.")}</div></div></section>`);
    sec.push(`<section><div class="sl">What’s drawing <span class="est">— the tab’s table while the battery carries the house</span></div><div class="band">
      <div class="row tall"><div class="grow"><div>Devices and their draws are set on the What’s drawing tab</div><div class="sub">Typical draws, LED figures, devices on plain sockets and hidden devices all moved there. The “Show devices that draw at least 20 W” setting is gone: every draw shows.</div></div><button type="button" class="btn sm" data-act="dw-goto" data-v="">Open Devices</button></div></div></section>`);
    // Who is asked
    const phones = [...(this._settings?.phones || []), ...(d.phones || [])].filter((x, i, a) => a.indexOf(x) === i);
    const have = new Set(d.phones || []);
    const avail = Object.keys(this._hass?.services?.notify || {}).filter((k) => k.startsWith("mobile_app_") && !phones.includes(k)).sort();
    const check = (act, v, on, name, small) => `<label class="check"><input type="checkbox" data-act="${act}" data-v="${esc(v)}"${on ? " checked" : ""}><span>${esc(name)}<small>${esc(small)}</small></span></label>`;
    const addList = this._s.addPhone ? `<div class="picker"><div class="pk-results">${avail.length ? avail.map((k) => `<button data-act="phone-pick" data-v="${esc(k)}"><b>${esc(this._phoneName(k))}</b><small>notify.${esc(k)}</small></button>`).join("")
      : `<div class="small" style="padding:10px 12px">No other phone has the Home Assistant app.</div>`}</div></div>` : "";
    sec.push(`<section><div class="sl">Who is asked <span class="est">— the first answer counts, the others are cleared</span></div><div class="band"><div class="who" data-field="phones">
      ${phones.map((p) => check("phone", p, have.has(p), this._phoneName(p), `Phone notification with Keep on / Turn off · notify.${p}`)).join("")}
      ${check("phone-add", "", this._s.addPhone, "Add another phone", "Any notify service from the Home Assistant app")}${addList}
      ${this._phoneAlert(d)}
      ${check("toggle", "ask_ha", d.ask_ha, "Home Assistant", "A notification in the sidebar, and the question on this page")}
      ${check("toggle", "ask_panels", d.ask_panels, "Panels · NSPanel Companion", "Panels show the question with Keep on / Turn off and a countdown. Answering on one closes it on the others.")}
      ${this._panelPicker(d)}
      ${ferrHtml(this._fieldErrFor("phones"))}</div>${this._testQuestion()}</div></section>`);
    // Charging
    const chg = !!d.charger_entity;
    sec.push(`<section><div class="sl">Charging</div><div class="band">
      <div class="row tall"><div class="grow"><div>Charge the battery through the charger outlet</div><div class="sub">The outlet is on the grid-only line, so it can only charge while the grid is on. Turning the outlet on or off by hand always wins; the next rule below picks up from there.${chg ? "" : " Pick the charger outlet in Devices to use it."}</div></div>${this._tog("manage_charging", d.manage_charging !== false, "Manage charging")}</div>
      <div class="form${chg && d.manage_charging !== false ? "" : " dim"}">${this._field("Start charging below", this._num("charge_start_below", d.charge_start_below, { min: 0, max: 100, unit: "%", aria: "Start charging below" }), "Left alone, the battery loses 1–5 % a day just being on.")}${
        this._field("Stop charging at", this._num("charge_stop_at", d.charge_stop_at, { min: 0, max: 100, unit: "%", aria: "Stop charging at" }), "Keep the battery’s own charge limit at this or higher.")}${
        this._field("After an outage, wait for a steady grid", this._num("steady_grid_min", d.steady_grid_min, { min: 1, max: 240, unit: "min", aria: "Wait for a steady grid" }), "For charging only: the battery’s AC is decided under When the power comes back. Starts again if the grid drops or the outlet restarts in the meantime.")}${
        this._field("Top up before a planned outage, from", this._num("topup_hours", d.topup_hours, { min: 0, max: 24, unit: "h before", aria: "Top up hours before" }), "Charges up to the stop level even above the start level, so the battery goes into the outage full.")}</div>
      ${this._chargeWaitAc(d, chg)}</div></section>`);
    // For your automations
    sec.push(`<section><div class="sl">For your automations</div><div class="band">
      <div class="evrow"><div class="codeline"><span class="code">backup_power_restored</span><span class="small" style="margin-left:12px">event</span></div>
        <div>Fired when the grid is back and has stayed on for ${d.steady_grid_min ?? 5} min. It says when the power went off and came back, how long it was out, and whether the outage was planned.</div>
        <div class="small">Example: when the power has been out for more than 30 min, restart Zigbee2MQTT once it’s back.</div>
        <pre class="snip">${esc(SNIP)}</pre></div>
      <div class="row tall"><div class="grow"><div>Also as sensors</div><div class="sub">Next planned outage, outages today and this month, hours without power this month, and whether an answer is awaited — for dashboards and your own automations.</div></div></div></div></section>`);
    sec.push(this._linkedModules());
    return `<main>${sec.join("")}</main>`;
  }

  /** Battery details: folded unless the viewer opened it (remembered in this browser) or a field there needs fixing. */
  _detailsOpen() {
    if (this._fieldErr && DETAIL_KEYS.has(this._fieldErr.field)) return true;
    if (DETAIL_KEYS.has(this._s.pk)) return true;
    if (this._s.det == null) {
      try { this._s.det = localStorage.getItem(DET_KEY) === "open"; } catch (_e) { this._s.det = false; }
    }
    return this._s.det;
  }

  /** The panels NSPanel Companion has found: [{id, name}], once the links have loaded. */
  _panelDevices() {
    return (this._links?.modules || []).find((m) => m.domain === "nspanel_companion")?.panel_devices || [];
  }

  /** Who is asked › Phones: how loudly a question arrives. */
  _phoneAlert(d) {
    const cur = d.phone_alert || "time_sensitive", none = !(d.phones || []).length;
    const opt = (v, label, small) => `<label class="check"><input type="radio" name="bp-pa" data-act="pa" data-v="${v}"${cur === v ? " checked" : ""}><span>${esc(label)}<small>${esc(small)}</small></span></label>`;
    return `<fieldset class="pn${none ? " dim" : ""}"${none ? " disabled" : ""}><legend class="sub">Phone alert</legend>
      ${opt("time_sensitive", "Time-sensitive", "The phone’s usual sound and volume; gets through Focus and Do Not Disturb. A muted phone stays muted.")}
      ${opt("critical", "Critical", "Full volume even when the phone is muted. For a phone that must wake someone.")}
      ${opt("normal", "Normal", "An ordinary notification: Focus and mute hold it back.")}</fieldset>`;
  }

  /** Who is asked › Panels: all of them (new ones too), or a tick per panel. */
  _panelPicker(d) {
    const devs = this._panelDevices();
    const all = d.panels == null || d.panels === "all";
    const on = new Set(all ? [] : d.panels);
    // "Only these" starts from the panels listed, so it waits until they are known (unless a choice is remembered).
    const wait = (v) => v === "only" && all && !devs.length && !this._s.pnMemo;
    const radio = (v, on_, label) => `<label class="check"><input type="radio" name="bp-pn" data-act="pn-mode" data-v="${v}"${on_ ? " checked" : ""}${wait(v) ? " disabled" : ""}><span>${esc(label)}</span></label>`;
    const list = all ? "" : `<div class="pn-list">${devs.length
      ? devs.map((p) => `<label class="check"><input type="checkbox" data-act="pn-dev" data-v="${esc(p.id)}"${on.has(p.id) ? " checked" : ""}><span>${esc(p.name)}</span></label>`).join("")
      : `<span class="small">No panels found.</span>`}</div>`;
    return `<fieldset class="pn${d.ask_panels ? "" : " dim"}"${d.ask_panels ? "" : " disabled"}><legend class="vh">Which panels are asked</legend>
      <div class="pn-mode">${radio("all", all, "All panels (new ones too)")}${radio("only", !all, "Only these")}</div>${list}</fieldset>`;
  }

  /** Who is asked › Send a test question: the button, and how the last test went. */
  _testQuestion() {
    const t = this._data?.test || { status: "idle" };
    const d = this._draft || {};
    const saved = this._settings || {};
    // The test goes to who is saved: with unsaved changes here it would not go where the ticks say.
    const unsaved = ["phones", "phone_alert", "ask_ha", "ask_panels", "panels"].some((k) => JSON.stringify(d[k] ?? null) !== JSON.stringify(saved[k] ?? null));
    const busy = this._s.busy === "tq";
    const off = busy || unsaved || t.status === "waiting";
    if (this._tqSeen !== t.status) { this._tqSeen = t.status; this._tqErr = null; }  // a new outcome replaces an old error
    let st = "";
    if (this._tqErr) st = `<div class="tq-st" role="alert">${esc(this._tqErr)}</div>`;
    else if (t.status === "waiting") st = `<div class="tq-st" role="status"><span>Sent at ${esc(this._hm(T(t.sent_at)))} · waiting for an answer…</span><button type="button" class="lnk" data-act="tq-cancel">Cancel</button></div>`;
    else if (t.status === "answered") st = `<div class="tq-st ok" role="status">✓ Test answered on ${esc(t.answered_by || "—")} at ${esc(this._hm(T(t.answered_at)))} · ${esc(TQ_ANSWER[t.answer] || "—")} · the others were cleared</div>`;
    else if (t.status === "cancelled") st = `<div class="tq-st" role="status">Test cancelled · ${esc(t.reason || "")}</div>`;
    else if (t.status === "expired") st = `<div class="tq-st" role="status">No answer in 10 min</div>`;
    return `<div class="tq"><button type="button" class="btn sm" data-act="tq-send"${off ? " disabled" : ""}>Send a test question</button><span class="hint">${
      unsaved ? "Save first — the test goes to who is saved." : "Sends Keep on / Turn off to everyone ticked above. Nothing is switched."}</span></div>${st}`;
  }

  async _testCall(type) {
    this._tqErr = null;
    this._s.busy = "tq";
    this._render();
    try {
      const r = await this._hass.callWS({ type });
      if (r?.test && this._data) this._data = { ...this._data, test: r.test };
    } catch (err) {
      this._tqErr = errText(err);
    }
    this._s.busy = null;
    this._render();
  }

  /** The Links kit's section, with NSPanel Companion as a plain row: it carries the questions, it isn't linked. */
  _linkedModules() {
    const html = this._lk.html();
    const ns = (this._links?.modules || []).find((m) => m.domain === "nspanel_companion");
    const row = ns ? `<div class="row"><div class="grow">NSPanel Companion <span class="small">— used for questions${ns.version ? ` · ${esc(ns.version)}` : ""} · ${plural(ns.panels ?? 0, "panel", "panels")}</span></div></div>`
      : this._links ? `<div class="row"><div class="grow small">No modules to link. None of the heating modules relates to Backup power.</div></div>` : "";
    const i = html.lastIndexOf("</div></section>");
    return i < 0 ? html : html.slice(0, i) + row + html.slice(i);
  }
}

customElements.get("ha-panel-backup-power-page") || customElements.define("ha-panel-backup-power-page", BackupPowerPage);
// The preview tool mounts the page under its own short tag.
customElements.get("backup-power-page") || customElements.define("backup-power-page", class extends BackupPowerPage {});
