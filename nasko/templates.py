"""The look of the presentations and pages Nasko makes. Everything ends up in ONE file with the photos inside, so it can't lose them."""
from __future__ import annotations

from html import escape

PALETTES = {                      # background, surface, text, soft text, accent, text on accent
    "night": ("#0c0d11", "#16181f", "#f2f3f7", "#a3a8b6", "#e4e9f1", "#0c0d11"), "forest": ("#0d1512", "#15211c", "#eef5f0", "#a0b5aa", "#8fd3a5", "#0d1512"),
    "sea": ("#0a1420", "#122133", "#edf4fb", "#9db2c8", "#6fc3f0", "#0a1420"), "sunset": ("#1a100f", "#271817", "#fbf0ea", "#c9aba0", "#ff9c6b", "#1a100f"),
    "stone": ("#f5f2ec", "#ffffff", "#24211c", "#6f685c", "#a4532b", "#ffffff"), "paper": ("#f7f8fa", "#ffffff", "#191c22", "#626a78", "#2c5fd6", "#ffffff"),
    "royal": ("#130e1e", "#1f172f", "#f4effc", "#b2a5c9", "#c3a0ff", "#130e1e"), "wine": ("#1a0d12", "#28151c", "#faedf0", "#c7a3ac", "#f08aa0", "#1a0d12"),
}

_BASE = """*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--bg);color:var(--text);font:18px/1.65 "Manrope","Segoe UI",system-ui,sans-serif;-webkit-font-smoothing:antialiased}
h1,h2,h3{font-family:"Playfair Display","Georgia",serif;font-weight:700;line-height:1.08;letter-spacing:-.015em;margin:0;text-wrap:balance}p{margin:0;text-wrap:pretty}
img{display:block;max-width:100%}a{color:var(--accent)}ul{margin:0;padding:0;list-style:none}li{position:relative;padding-left:1.5em}li+li{margin-top:.55em}li::before{content:"";position:absolute;left:0;top:.68em;width:.75em;height:2px;background:var(--accent)}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}html{scroll-behavior:auto}}"""
_FONTS = '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;700&family=Playfair+Display:wght@600;700&display=swap">'


def _head(plan: dict, css: str) -> str:
    bg, surface, text, soft, accent, on = PALETTES.get(plan.get("palette", ""), PALETTES["night"])
    return (f'<!doctype html>\n<html lang="{escape(plan.get("language", "en"))}">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{escape(plan["title"])}</title>\n{_FONTS}\n'
            f"<style>\n:root{{--bg:{bg};--surface:{surface};--text:{text};--soft:{soft};--accent:{accent};--on:{on}}}\n{_BASE}\n{css}\n</style>\n</head>\n")


def _img(src: str | None, alt: str, cls: str = "") -> str:
    return f'<img{f" class={cls!r}" if cls else ""} src="{src}" alt="{escape(alt)}">' if src else ""


def _bullets(s: dict) -> str:
    items = [b for b in s.get("bullets") or [] if str(b).strip()]
    return "<ul>" + "".join(f"<li>{escape(str(b))}</li>" for b in items) + "</ul>" if items else ""


def _facts(plan: dict) -> list[dict]:
    return [f for f in plan.get("facts") or [] if isinstance(f, dict) and f.get("number") and f.get("label")][:4]


def _credits(photos: list[dict], plan: dict) -> tuple[str, str]:
    rows = "".join(f'<li>{escape(p["title"])}, {escape(p["author"])}, {escape(p["license"])}' + (f' (<a href="{escape(p["source"])}">source</a>)' if p["source"].startswith("http") else "") + "</li>" for p in photos)
    links = "".join(f'<li><a href="{escape(s["url"])}">{escape(s["title"])}</a></li>' for s in plan.get("sources") or [])
    return rows, links


WORDS = {"bg": ("Снимки", "Източници"), "de": ("Fotos", "Quellen"), "es": ("Fotos", "Fuentes"), "en": ("Photos", "Sources")}

_SLIDE_CSS = """body{overflow:hidden}.deck{height:100vh;height:100dvh;position:relative}
.slide{position:absolute;inset:0;display:grid;opacity:0;visibility:hidden;overflow:hidden;transition:opacity .6s,visibility .6s}.slide.on{opacity:1;visibility:visible}
.cover{align-items:end;padding:8vw 7vw 9vw}.cover img,.end img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.cover::before,.end::before{content:"";position:absolute;inset:0;z-index:1;background:linear-gradient(to top,rgba(0,0,0,.86),rgba(0,0,0,.28) 55%,rgba(0,0,0,.35))}
.cover>div,.end>div{position:relative;z-index:2;color:#fff;max-width:min(100%,1150px)}.cover h1{font-size:clamp(46px,9vw,132px)}.cover p{font-size:clamp(18px,2vw,27px);margin-top:.9em;color:rgba(255,255,255,.86);max-width:32em}.slide.on.cover img{animation:drift 16s ease-out both}@keyframes drift{from{transform:scale(1.09)}}
.split{grid-template-columns:1.05fr 1fr}.split figure{margin:0;position:relative;overflow:hidden;min-height:0}.split figure img{width:100%;height:100%;object-fit:cover;position:absolute;inset:0}.split figcaption{position:absolute;left:0;top:0;padding:9px 16px;font-size:13.5px;background:rgba(0,0,0,.62);color:#fff}
.split .say,.plain .say{align-self:center;padding:5vw 5vw 7vw;display:grid;gap:1.3em;max-width:44em;max-height:100%;overflow:auto}.split:nth-of-type(odd) figure{order:2}.say h2{font-size:clamp(32px,4.2vw,64px)}.say p,.say li{font-size:clamp(17px,1.5vw,23px);color:var(--soft)}.say li{color:var(--text)}
.slide.on .say>*{animation:rise .7s both}.slide.on .say>*:nth-child(2){animation-delay:.12s}.slide.on .say>*:nth-child(3){animation-delay:.24s}@keyframes rise{from{opacity:0;transform:translateY(22px)}}
.numbers{align-content:center;padding:6vw 7vw;gap:5vw}.numbers h2{font-size:clamp(32px,4.2vw,64px)}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:3vw}.grid b{display:flex;align-items:flex-end;min-height:clamp(40px,4.6vw,80px);white-space:nowrap;font:700 1em/1 "Playfair Display",Georgia,serif;font-size:min(clamp(40px,4.6vw,80px),calc(32vw/var(--n)));color:var(--accent)}.grid span{display:block;margin-top:.7em;color:var(--soft)}
.end{place-items:center;text-align:center;padding:6vw}.end h2{font-size:clamp(36px,5.5vw,84px)}.end p{margin-top:1em;font-size:clamp(17px,1.7vw,24px);color:rgba(255,255,255,.86)}.about{align-content:center;padding:6vw 7vw;gap:2em;overflow:auto}.about h2{font-size:34px}.about li{font-size:14.5px;color:var(--soft);overflow-wrap:anywhere}
.bar{position:fixed;right:22px;bottom:22px;width:min(330px,calc(100vw - 44px));z-index:9;display:flex;align-items:center;gap:12px;padding:7px 18px 7px 7px;color:#fff;background:rgba(12,13,17,.74);backdrop-filter:blur(10px);border-radius:99px;font-size:14px}.bar button{width:44px;height:44px;border:0;border-radius:50%;background:rgba(255,255,255,.12);color:inherit;font-size:18px;cursor:pointer}.bar button:hover{background:rgba(255,255,255,.24)}.bar i{flex:1;height:2px;background:rgba(255,255,255,.3)}.bar i::before{content:"";display:block;height:100%;width:var(--p,0);background:currentColor;transition:width .4s}
@media(max-width:760px){.grid b{font-size:min(48px,calc(140vw/var(--n)))}.split{grid-template-columns:1fr;grid-template-rows:38% 1fr}.split:nth-of-type(odd) figure{order:0}.split .say,.plain .say{align-self:start;padding:26px 22px 96px}.numbers{padding:30px 22px 96px;align-content:start;overflow:auto}.cover{padding:24px 22px 110px}}
@media print{body{overflow:visible}.deck{height:auto}.slide{position:relative;height:100vh;opacity:1;visibility:visible;page-break-after:always}.bar{display:none}}"""

_SLIDE_JS = """const s=[...document.querySelectorAll('.slide')],bar=document.querySelector('.bar i'),num=document.querySelector('.bar span');let at=0;
function go(n){at=Math.max(0,Math.min(s.length-1,n));s.forEach((x,i)=>x.classList.toggle('on',i===at));bar.style.setProperty('--p',100*(at+1)/s.length+'%');num.textContent=(at+1)+' / '+s.length}
document.querySelector('.back').onclick=()=>go(at-1);document.querySelector('.next').onclick=()=>go(at+1);
addEventListener('keydown',e=>{if(['ArrowRight','ArrowDown','PageDown',' ','Enter'].includes(e.key)){e.preventDefault();go(at+1)}else if(['ArrowLeft','ArrowUp','PageUp','Backspace'].includes(e.key)){e.preventDefault();go(at-1)}else if(e.key==='Home')go(0);else if(e.key==='End')go(s.length-1);else if(e.key.toLowerCase()==='f')document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen()});
let x0=null;addEventListener('touchstart',e=>{x0=e.touches[0].clientX},{passive:true});addEventListener('touchend',e=>{if(x0===null)return;const d=e.changedTouches[0].clientX-x0;x0=null;if(Math.abs(d)>50)go(at+(d<0?1:-1))});
let w=0;addEventListener('wheel',e=>{const t=Date.now();if(t-w>700&&Math.abs(e.deltaY)>12&&!e.target.closest('.say,.about')){w=t;go(at+(e.deltaY>0?1:-1))}},{passive:true});go(0);"""


def slides(plan: dict, pics: list[str | None], used: list[dict]) -> str:
    """pics: a picture for the cover, then one for each section."""
    photos_w, sources_w = WORDS.get(plan.get("language", "en"), WORDS["en"])
    out = [f'<section class="slide cover">{_img(pics[0], plan["title"])}<div><h1>{escape(plan["title"])}</h1><p>{escape(plan.get("subtitle", ""))}</p></div></section>']
    for s, pic in zip(plan["sections"], pics[1:]):
        say = f'<div class="say"><h2>{escape(s["heading"])}</h2>' + (f'<p>{escape(s["text"])}</p>' if s.get("text") else "") + _bullets(s) + "</div>"
        out.append(f'<section class="slide split"><figure>{_img(pic, s.get("caption") or s["heading"])}' + (f'<figcaption>{escape(s["caption"])}</figcaption>' if s.get("caption") and s["caption"] != s["heading"] else "") + f"</figure>{say}</section>"
                   if pic else f'<section class="slide plain">{say}</section>')
    if _facts(plan):
        out.insert(2 if len(out) > 2 else len(out), f'<section class="slide numbers"><h2>{escape(plan.get("facts_title") or plan["title"])}</h2><div class="grid">' + "".join(f'<div><b style="--n:{max(4, len(str(f["number"])))}">{escape(str(f["number"]))}</b><span>{escape(str(f["label"]))}</span></div>' for f in _facts(plan)) + "</div></section>")
    if plan.get("closing"):
        out.append(f'<section class="slide end">{_img(pics[0], plan["title"])}<div><h2>{escape(plan["closing"])}</h2></div></section>')
    rows, links = _credits(used, plan)
    if rows or links:
        out.append('<section class="slide about">' + (f"<div><h2>{sources_w}</h2><ul>{links}</ul></div>" if links else "") + (f"<div><h2>{photos_w}</h2><ul>{rows}</ul></div>" if rows else "") + "</section>")
    return _head(plan, _SLIDE_CSS) + '<body>\n<main class="deck">\n' + "\n".join(out) + f'\n</main>\n<nav class="bar"><button class="back" aria-label="Back">&larr;</button><button class="next" aria-label="Next">&rarr;</button><i></i><span></span></nav>\n<script>\n{_SLIDE_JS}\n</script>\n</body>\n</html>\n'


_PAGE_CSS = """.hero{position:relative;min-height:92vh;display:grid;align-items:end;padding:7vw;overflow:hidden}.hero img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;animation:drift 18s ease-out both}@keyframes drift{from{transform:scale(1.08)}}.hero::after{content:"";position:absolute;inset:0;background:linear-gradient(to top,rgba(0,0,0,.84),rgba(0,0,0,.2) 60%,rgba(0,0,0,.34))}
.hero div{position:relative;z-index:1;color:#fff}.hero h1{font-size:clamp(50px,10vw,150px)}.hero p{max-width:34em;font-size:clamp(18px,1.8vw,24px);margin-top:1em;color:rgba(255,255,255,.88)}
nav{position:sticky;top:0;z-index:5;display:flex;gap:26px;overflow-x:auto;padding:16px 7vw;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(12px);font-size:15px;scrollbar-width:none}nav a{color:var(--soft);text-decoration:none;white-space:nowrap}nav a:hover{color:var(--text)}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:34px;padding:7vw 7vw 2vw;max-width:1360px;margin:auto}.facts b{display:flex;align-items:flex-end;min-height:clamp(40px,5vw,72px);white-space:nowrap;font:700 1em/1 "Playfair Display",Georgia,serif;font-size:min(clamp(40px,5vw,72px),calc(30vw/var(--n)));color:var(--accent)}.facts span{display:block;margin-top:.7em;color:var(--soft);font-size:16px}
.part{display:grid;grid-template-columns:1fr 1.1fr;gap:6vw;align-items:center;padding:6vw 7vw;max-width:1360px;margin:auto;scroll-margin-top:50px}.part:nth-of-type(even) figure{order:-1}.part figure{margin:0}.part figure img{width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:6px}.part figcaption{font-size:14px;color:var(--soft);margin-top:10px}
.part div{display:grid;gap:1.2em}.part h2{font-size:clamp(32px,4vw,56px)}.part p{color:var(--soft)}.wide{grid-template-columns:minmax(0,46em)}
.close{padding:9vw 7vw;text-align:center;background:var(--surface)}.close h2{font-size:clamp(32px,5vw,72px)}footer{padding:5vw 7vw;font-size:14px;color:var(--soft);max-width:1360px;margin:auto}footer summary{cursor:pointer}footer li{overflow-wrap:anywhere}footer ul{margin:14px 0 22px}
@supports(animation-timeline:view()){.part figure,.part div{animation:show both;animation-timeline:view();animation-range:entry 0% entry 45%}@keyframes show{from{opacity:.15;transform:translateY(40px)}}}
@media(max-width:820px){.facts b{font-size:min(46px,calc(140vw/var(--n)))}.part{grid-template-columns:1fr;gap:26px;padding:44px 22px}.part:nth-of-type(even) figure{order:0}.hero{padding:26px 22px 44px;min-height:82vh}nav,.facts,footer{padding-left:22px;padding-right:22px}}"""


def page(plan: dict, pics: list[str | None], used: list[dict]) -> str:
    photos_w, sources_w = WORDS.get(plan.get("language", "en"), WORDS["en"])
    out = [f'<header class="hero">{_img(pics[0], plan["title"])}<div><h1>{escape(plan["title"])}</h1><p>{escape(plan.get("subtitle", ""))}</p></div></header>',
           "<nav>" + "".join(f'<a href="#p{i}">{escape(s["heading"])}</a>' for i, s in enumerate(plan["sections"])) + "</nav>"]
    if _facts(plan):
        out.append('<div class="facts">' + "".join(f'<div><b style="--n:{max(4, len(str(f["number"])))}">{escape(str(f["number"]))}</b><span>{escape(str(f["label"]))}</span></div>' for f in _facts(plan)) + "</div>")
    for i, (s, pic) in enumerate(zip(plan["sections"], pics[1:])):
        text = f'<div><h2>{escape(s["heading"])}</h2>' + (f'<p>{escape(s["text"])}</p>' if s.get("text") else "") + _bullets(s) + "</div>"
        fig = f'<figure>{_img(pic, s.get("caption") or s["heading"])}' + (f'<figcaption>{escape(s["caption"])}</figcaption>' if s.get("caption") and s["caption"] != s["heading"] else "") + "</figure>" if pic else ""
        out.append(f'<section class="part{"" if pic else " wide"}" id="p{i}">{text}{fig}</section>')
    if plan.get("closing"):
        out.append(f'<section class="close"><h2>{escape(plan["closing"])}</h2></section>')
    rows, links = _credits(used, plan)
    if rows or links:
        out.append(f"<footer><details><summary>{sources_w}, {photos_w.lower()}</summary>" + (f"<ul>{links}</ul>" if links else "") + (f"<ul>{rows}</ul>" if rows else "") + "</details></footer>")
    return _head(plan, _PAGE_CSS) + "<body>\n" + "\n".join(out) + "\n</body>\n</html>\n"
