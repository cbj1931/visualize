"""embed.py - turn a visualize HTML draft into a file that makes no network requests.

The draft may reference libraries with jsDelivr / unpkg URLs and Google Fonts. Those URLs are only
identifiers: this script never trusts a CDN for code.

  * npm code (cdn.jsdelivr.net/npm/..., unpkg.com/...) is taken from the package tarball on
    registry.npmjs.org, checked against the registry's sha512 integrity, and - unless the exact file is in
    lock.json - only from versions published at least --min-age-days ago (default 7). Version ranges
    (d3@7, mermaid@11) resolve to a locked version when one fits, else to the newest old-enough release.
  * Files listed in lock.json must match their recorded sha256, or the run stops.
  * Google Fonts CSS and font files are downloaded over HTTPS once and kept with their sha256.
  * Any other remote source (e.g. cdn.tailwindcss.com) is refused: it cannot be verified.
  * ES-module importmaps are rewritten to data: modules; a Content-Security-Policy meta tag then blocks
    every network request from the page.

Downloads are cached in ~/.claude/visualize-offline (override with VISUALIZE_OFFLINE_HOME).

usage:
  python embed.py page.html [--out other.html] [--verify] [--min-age-days N] [--update-lock]
    --verify       render the result in headless Edge/Chrome with the network cut off; report console
                   errors and a blank page; screenshot saved as last-verify.png in the cache folder
    --update-lock  (maintainers) record the npm files used by this page in lock.json

exit codes: 0 clean, 1 verify found errors or a blank page, 2 something could not be embedded
"""
import argparse, base64, datetime, hashlib, io, json, mimetypes, os, re, shutil, subprocess, sys, tarfile
import tempfile, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK = HERE / "lock.json"
HOME = Path(os.environ.get("VISUALIZE_OFFLINE_HOME", Path.home() / ".claude" / "visualize-offline"))
CACHE = HOME / "cache"
MANIFEST = HOME / "manifest.json"
REGISTRY = "https://registry.npmjs.org"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
FONT_HOSTS = ("fonts.googleapis.com", "fonts.gstatic.com")
CSP = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; "
       "script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; img-src data: blob:; "
       "form-action 'none'\">")  # default-src does not cover form submissions
NAMESPACE_OK = re.compile(r"https?://www\.w3\.org/")

CACHE.mkdir(parents=True, exist_ok=True)
manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
lock = json.loads(LOCK.read_text(encoding="utf-8")) if LOCK.exists() else {"npm": {}}
used_npm = {}            # "pkg@version/path" -> sha256, for --update-lock
MIN_AGE_DAYS = 7


class Unverifiable(Exception):
    pass


def http_get(url, accept=None):
    headers = {"User-Agent": UA}
    if accept:
        headers["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as r:
        return r.read()


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def cache_put(key, data, **meta):
    h = sha256(data)
    (CACHE / h[:32]).write_bytes(data)
    manifest[key] = {"file": h[:32], "sha256": h, "size": len(data), "date": datetime.date.today().isoformat(), **meta}
    MANIFEST.write_text(json.dumps(manifest, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def cache_get(key):
    entry = manifest.get(key)
    if not entry:
        return None
    path = CACHE / entry["file"]
    if not path.exists():
        return None
    data = path.read_bytes()
    if sha256(data) != entry["sha256"]:
        sys.exit(f"cached file for {key} does not match its recorded sha256 - refusing (delete it to refetch)")
    return data


# ---------------------------------------------------------------- npm
_packuments = {}


def packument(pkg):
    if pkg not in _packuments:
        _packuments[pkg] = json.loads(http_get(f"{REGISTRY}/{pkg.replace('/', '%2F')}"))
    return _packuments[pkg]


def vtuple(v):
    return tuple(int(x) for x in v.split("."))


def satisfies(v, spec):
    if "-" in v or not re.fullmatch(r"\d+\.\d+\.\d+", v):
        return False
    t = vtuple(v)
    if spec in ("", "latest", "*", "x"):
        return True
    m = re.fullmatch(r"([\^~]?)(\d+)(?:\.(\d+))?(?:\.(\d+))?", spec)
    if not m:
        raise Unverifiable(f"unsupported version range '{spec}'")
    op, parts = m[1], [int(x) for x in m.groups()[1:] if x is not None]
    if not op:
        return list(t[:len(parts)]) == parts
    base = tuple(parts + [0] * (3 - len(parts)))
    if t < base:
        return False
    if op == "~" or (op == "^" and base[0] == 0):
        return t[:2] == base[:2]
    return t[0] == base[0]


LOCK_KEY = re.compile(r"^((?:@[^/]+/)?[^@/]+)@([^/]+)(/.*)$")


def resolve(pkg, spec):
    locked = {m[2] for m in map(LOCK_KEY.match, lock.get("npm", {})) if m and m[1] == pkg}
    locked = [v for v in locked if satisfies(v, spec)]
    if locked:
        return max(locked, key=vtuple)
    doc = packument(pkg)
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=MIN_AGE_DAYS)
    ok = [v for v in doc["versions"] if satisfies(v, spec)
          and datetime.datetime.fromisoformat(doc["time"][v].replace("Z", "+00:00")) <= cutoff]
    if not ok:
        raise Unverifiable(f"no release of {pkg}@{spec} is older than {MIN_AGE_DAYS} days")
    return max(ok, key=vtuple)


def default_path(pkg, version):
    meta = packument(pkg)["versions"][version]
    for field in ("jsdelivr", "unpkg", "browser", "main"):
        p = meta.get(field)
        if isinstance(p, str) and p:
            return "/" + p.lstrip("./")
    raise Unverifiable(f"{pkg}@{version}: no default file; give the path explicitly")


def npm_tarball(pkg, version):
    key = f"tarball:{pkg}@{version}"
    data = cache_get(key)
    if data is not None:
        return data
    doc = packument(pkg)
    meta = doc["versions"][version]
    published = datetime.datetime.fromisoformat(doc["time"][version].replace("Z", "+00:00"))
    data = http_get(meta["dist"]["tarball"])
    algo, b64 = meta["dist"]["integrity"].split("-", 1)
    if algo != "sha512" or base64.b64encode(hashlib.sha512(data).digest()).decode() != b64:
        raise Unverifiable(f"{pkg}@{version}: tarball does not match the registry's integrity hash")
    cache_put(key, data, integrity=meta["dist"]["integrity"], published=published.isoformat())
    return data


def npm_file(pkg, spec, path):
    version = resolve(pkg, spec)
    path = path or default_path(pkg, version)
    key = f"{pkg}@{version}{path}"
    locked = lock.get("npm", {}).get(key)
    if not locked:
        published = datetime.datetime.fromisoformat(packument(pkg)["time"][version].replace("Z", "+00:00"))
        age = (datetime.datetime.now(datetime.timezone.utc) - published).days
        if age < MIN_AGE_DAYS:
            raise Unverifiable(f"{pkg}@{version} was published {age} days ago (minimum {MIN_AGE_DAYS})")
    data = cache_get("npm:" + key)
    if data is None:
        with tarfile.open(fileobj=io.BytesIO(npm_tarball(pkg, version)), mode="r:gz") as tar:
            names = {m.name.split("/", 1)[1]: m for m in tar.getmembers() if "/" in m.name and m.isfile()}
            want = path.lstrip("/")
            if want not in names and want.endswith(".min.js") and want[:-7] + ".js" in names:
                want = want[:-7] + ".js"          # jsDelivr minifies on the fly; npm ships the plain build
            if want not in names:
                raise Unverifiable(f"{pkg}@{version} has no file {path}")
            data = tar.extractfile(names[want]).read()
        cache_put("npm:" + key, data)
    if locked and sha256(data) != locked:
        sys.exit(f"{key} does not match lock.json - refusing")
    used_npm[key] = sha256(data)
    return data, f"https://cdn.jsdelivr.net/npm/{pkg}@{version}{path}"


def parse_npm_url(url):
    m = re.match(r"https://(?:cdn\.jsdelivr\.net/npm|unpkg\.com)/((?:@[^/@]+/)?[^/@?#]+)(?:@([^/?#]+))?(/[^?#]*)?", url)
    return (m[1], m[2] or "latest", m[3] or "") if m else None


def fetch(url):
    """bytes for url and a canonical URL (used to resolve relative references)."""
    npm = parse_npm_url(url)
    if npm:
        return npm_file(*npm)
    host = urllib.parse.urlparse(url).hostname or ""
    if host in FONT_HOSTS:
        data = cache_get(url)
        if data is None:
            data = http_get(url)
            cache_put(url, data)
        return data, url
    raise Unverifiable(f"refusing unverifiable source {url} (only npm packages via jsDelivr/unpkg and Google Fonts)")


# ---------------------------------------------------------------- embedding
def data_uri(url):
    data, real = fetch(url)
    mime = "font/woff2" if real.endswith(".woff2") else mimetypes.guess_type(real.split("?")[0])[0] or "application/octet-stream"
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def inline_css(url, problems, depth=0):
    css, real = fetch(url)
    css = css.decode("utf-8")
    base = real.rsplit("/", 1)[0] + "/"

    def absolute(u):
        u = u.strip("'\" ")
        return None if u.startswith(("data:", "#")) or not u else urllib.parse.urljoin(base, u)

    def imp(m):
        u = absolute(m[1])
        return inline_css(u, problems, depth + 1) if u and depth < 3 else ""
    css = re.sub(r"@import\s+(?:url\()?['\"]?([^'\")\s;]+)['\"]?\)?[^;]*;", imp, css)

    def rep(m):
        u = absolute(m[1])
        if not u:
            return m[0]
        try:
            return f"url({data_uri(u)})"
        except Unverifiable as e:
            problems.append(str(e))
            return "url()"
        except Exception:
            return "url()"   # optional asset missing from the package (e.g. a theme image)
    return re.sub(r"url\(([^)]+)\)", rep, css)


def parse_ranges(rng):
    out = []
    for part in rng.split(","):
        part = part.strip().upper().replace("U+", "")
        if "?" in part:
            out.append((int(part.replace("?", "0"), 16), int(part.replace("?", "F"), 16)))
        elif "-" in part:
            lo, hi = part.split("-"); out.append((int(lo, 16), int(hi, 16)))
        else:
            out.append((int(part, 16), int(part, 16)))
    return out


def google_fonts(url, used):
    css = fetch(url)[0].decode("utf-8")
    groups = {}
    for body in re.findall(r"@font-face\s*{([^}]*)}", css):
        get = lambda k: (re.search(k + r"\s*:\s*([^;]+);", body) or [None, None])[1]
        fam, style, weight, rng = get("font-family"), get("font-style"), get("font-weight"), get("unicode-range")
        src = re.search(r"url\(([^)]+)\)", body)[1]
        if rng and not any(lo <= c <= hi for lo, hi in parse_ranges(rng) for c in used):
            continue
        groups.setdefault((fam, style, src, rng), set()).add(int(weight.split()[0]))
    out = []
    for (fam, style, src, rng), ws in groups.items():
        w = f"{min(ws)} {max(ws)}" if len(ws) > 1 else str(min(ws))
        r = f" unicode-range: {rng};" if rng else ""
        out.append(f"@font-face {{ font-family: {fam}; font-style: {style}; font-weight: {w}; font-display: block;"
                   f" src: url({data_uri(src)}) format('woff2');{r} }}")
    return "\n".join(out)


def embed_importmap(html, problems):
    """Point every importmap entry the page uses at a data: module (ES-module libraries such as Three.js)."""
    m = re.search(r'(<script[^>]+type=["\']importmap["\'][^>]*>)(.*?)(</script>)', html, re.S)
    if not m:
        return html
    imports = json.loads(m[2]).get("imports", {})
    modules = "".join(re.findall(r'<script[^>]+type=["\']module["\'][^>]*>(.*?)</script>', html, re.S))
    queue, out = list(set(re.findall(r"""(?:from|import)\s*\(?\s*['"]([^'"]+)['"]""", modules))), {}
    while queue:
        spec = queue.pop()
        if spec in out or spec.startswith(("http", ".", "/")):
            continue
        url = imports.get(spec) or next((imports[k] + spec[len(k):] for k in imports
                                         if k.endswith("/") and spec.startswith(k)), None)
        if not url:
            continue
        try:
            code = fetch(url)[0].decode("utf-8")
        except Unverifiable as e:
            problems.append(str(e)); continue
        rel = re.findall(r"""(?:from|import)\s*\(?\s*['"](\.{1,2}/[^'"]+)['"]""", code)
        if rel:
            problems.append(f"module {spec} imports relative files {rel[:3]} - cannot embed")
        out[spec] = "data:text/javascript;base64," + base64.b64encode(code.encode()).decode()
        queue += re.findall(r"""(?:from|import)\s*\(?\s*['"]([^'"./][^'"]*)['"]""", code)
    return html[:m.start()] + m[1] + json.dumps({"imports": out}) + m[3] + html[m.end():]


def embed(html):
    used = {ord(c) for c in html} | set(range(0x20, 0x7F))
    problems = []
    html = embed_importmap(html, problems)
    for m in re.finditer(r"""(?:import\s[^;]*?from\s*|import\s*\(\s*)['"](https?://[^'"]+)""", html):
        problems.append(f"ES module import straight from a URL (use an importmap): {m[1]}")

    def guarded(fn, fallback):
        def run(m):
            try:
                return fn(m)
            except Unverifiable as e:
                problems.append(str(e))
                return fallback(m)
        return run

    html = re.sub(r'<link[^>]+rel=["\']preconnect["\'][^>]*>\s*', "", html)
    html = re.sub(r'<link[^>]+href="(https://fonts\.googleapis\.com/css2?[^"]+)"[^>]*>',
                  guarded(lambda m: "<style>\n" + google_fonts(m[1].replace("&amp;", "&"), used) + "\n</style>",
                          lambda m: m[0]), html)
    html = re.sub(r'<link(?=[^>]*rel=["\']stylesheet)[^>]+href="(https?://[^"]+)"[^>]*>',
                  guarded(lambda m: "<style>\n" + inline_css(m[1], problems) + "\n</style>", lambda m: m[0]), html)

    def script(m):
        attrs = re.sub(r'\s(integrity|crossorigin)="[^"]*"|\s(defer|async)\b', "", m[1] + m[3])
        data, real = fetch(m[2])
        code = data.decode("utf-8").replace("</script", "<\\/script")
        return f'<script data-embedded="{real}"{attrs}>\n{code}\n</script>'
    html = re.sub(r'<script([^>]*?)\ssrc="(https?://[^"]+)"([^>]*)>\s*</script>', guarded(script, lambda m: m[0]), html)

    if "Content-Security-Policy" not in html:
        csp = CSP.replace("script-src 'unsafe-inline'", "script-src 'unsafe-inline' data:") if "data:text/javascript" in html else CSP
        html = re.sub(r"(<head[^>]*>)", lambda m: m[1] + "\n" + csp, html, count=1)

    own = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", "", html, flags=re.S)
    for u in sorted(set(re.findall(r'(?:src|href)=["\'](https?://[^"\']+)', own))):
        if not NAMESPACE_OK.match(u) and not re.search(r'<a\s[^>]*href=["\']' + re.escape(u), own):
            problems.append(f"remote resource: {u}")
    page_js = "".join(re.findall(r"<script(?![^>]*data-embedded)[^>]*>(.*?)</script>", html, re.S))
    for u in sorted(set(re.findall(r"""['"`](https?://[^'"`\s]+)""", page_js))):
        if not NAMESPACE_OK.match(u) and not u.startswith("data:"):
            problems.append(f"URL in page script (map tiles? fetch?): {u}")
    return html, problems


# ---------------------------------------------------------------- verify
def png_colours(path):
    """Distinct colours on a sparse grid of an 8-bit RGB/RGBA PNG (stdlib only)."""
    import struct, zlib
    raw = Path(path).read_bytes(); pos, idat = 8, b""
    while pos < len(raw):
        ln, typ = struct.unpack(">I4s", raw[pos:pos + 8]); chunk = raw[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", chunk[:10])
        elif typ == b"IDAT":
            idat += chunk
        pos += 12 + ln
    bpp = {6: 4, 2: 3}[ctype]; stride = w * bpp; data = zlib.decompress(idat)
    prev, colours = bytearray(stride), set()
    for y in range(h):
        f, row = data[y * (stride + 1)], bytearray(data[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = row[i - bpp] if i >= bpp else 0; b = prev[i]; c = prev[i - bpp] if i >= bpp else 0
            if f == 1: row[i] = (row[i] + a) & 255
            elif f == 2: row[i] = (row[i] + b) & 255
            elif f == 3: row[i] = (row[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c; pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        if y % 16 == 0:
            colours.update(bytes(row[x:x + 3]) for x in range(0, stride, bpp * 16))
        prev = row
    return colours


def find_browser():
    for p in [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]:
        if os.path.exists(p):
            return p
    for name in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)


def verify(path):
    exe = find_browser()
    if not exe:
        print("verify: no Edge/Chrome/Chromium found"); return 1
    shot = HOME / "last-verify.png"
    prof = tempfile.mkdtemp(prefix="embed-verify-")
    try:
        r = subprocess.run([exe, "--headless=new", "--hide-scrollbars", "--window-size=1280,900", f"--user-data-dir={prof}",
                            "--proxy-server=127.0.0.1:9", "--virtual-time-budget=8000", "--enable-logging=stderr", "--v=0",
                            "--use-angle=swiftshader", "--enable-unsafe-swiftshader", f"--screenshot={shot}",
                            Path(path).resolve().as_uri()],
                           capture_output=True, text=True, timeout=120, encoding="utf-8", errors="ignore")
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    errs = [re.sub(r'.*CONSOLE[^"]*', "", l)[:200] for l in r.stderr.splitlines()
            if "CONSOLE" in l and "chrome-extension" not in l
            and re.search(r"Uncaught|Error|Failed|violates|Refused|not defined|Cannot", l)]
    blank = None
    try:
        blank = len(png_colours(shot)) < 12
    except Exception as e:
        print(f"  (could not analyse screenshot: {e})")
    print(f"verify (offline): screenshot {shot}")
    print(f"  console errors: {len(errs)}" + "".join(f"\n    {e}" for e in errs[:8]))
    if blank:
        print("  WARNING: the page looks blank (almost a single colour)")
    return 1 if (errs or blank) else 0


def main():
    global MIN_AGE_DAYS
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("html"); ap.add_argument("--out"); ap.add_argument("--verify", action="store_true")
    ap.add_argument("--min-age-days", type=int, default=7); ap.add_argument("--update-lock", action="store_true")
    a = ap.parse_args()
    MIN_AGE_DAYS = a.min_age_days
    src = Path(a.html).read_text(encoding="utf-8")
    out, problems = embed(src)
    dest = Path(a.out or a.html)
    dest.write_text(out, encoding="utf-8")
    print(f"embedded: {dest}  ({len(src.encode()) // 1024} KB -> {len(out.encode()) // 1024} KB)")
    for k in sorted(used_npm):
        print(f"  npm {k}" + ("  [locked]" if k in lock.get("npm", {}) else "  [verified against registry]"))
    for p in problems:
        print(f"  NOT OFFLINE: {p}")
    if a.update_lock:
        lock.setdefault("npm", {}).update(used_npm)
        LOCK.write_text(json.dumps(lock, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"  lock.json updated ({len(used_npm)} entries)")
    code = 2 if problems else 0
    if a.verify:
        code = max(code, verify(dest))
    sys.exit(code)


if __name__ == "__main__":
    main()
