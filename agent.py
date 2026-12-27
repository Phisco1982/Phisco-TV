#!/usr/bin/env python3
"""Agent : collecte, filtre et teste les chaînes autorisées (sport et généralistes), puis écrit chaines.json."""
import json, re, sys, unicodedata, urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://iptv-org.github.io/api/"
CONTINENTS = ["Africa", "Europe", "Asia", "North America", "South America", "Oceania"]
FR = dict(zip(CONTINENTS, ["Afrique", "Europe", "Asie", "Amérique du Nord", "Amérique du Sud", "Océanie"]))
SEUIL_PAYS = 3  # à partir de 3 chaînes, un pays a sa propre rubrique

def norm(t):
    t = unicodedata.normalize("NFD", t.lower())
    return re.sub(r"[^a-z0-9+]", "", t)

def charger(nom):
    with urllib.request.urlopen(API + nom + ".json", timeout=60) as r:
        return json.load(r)

def fonctionne(url):
    """Vrai si le flux répond ET peut être lu depuis un navigateur (CORS)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Origin": "https://exemple.github.io"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return bool(r.headers.get("Access-Control-Allow-Origin")) and r.read(7) == b"#EXTM3U"
    except Exception:
        return False

EMBED = "https://www.youtube.com/embed/{}?autoplay=1&playsinline=1"
UA = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"}

def direct_youtube(handle):
    """Identifiant de la vidéo EN DIRECT de la chaîne, si elle diffuse et autorise l'intégration."""
    try:
        req = urllib.request.Request("https://www.youtube.com/" + handle + "/live", headers=UA)
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "ignore")
        m = re.search(r'rel="canonical" href="https://www.youtube.com/watch\?v=([\w-]{11})"', html)
        if not m or '"isLiveNow":true' not in html:
            return None
        urllib.request.urlopen("https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v=" + m.group(1), timeout=15)
        return m.group(1)  # l'oembed répond 200 seulement si l'intégration est autorisée
    except Exception:
        return None

def lire_autorisees():
    noms, manuelles = set(), []
    for ligne in open("autorisees.txt", encoding="utf-8"):
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        p = [x.strip() for x in ligne.split("|")]
        if len(p) == 3:
            manuelles.append({"nom": p[0], "code": p[1].upper(), "url": p[2]})
        else:
            noms.add((norm(p[0]), p[1].upper() if len(p) > 1 else ""))
    return noms, manuelles

def main():
    noms, candidats = lire_autorisees()
    chaines, flux, pays, regions, bloc = (charger(n) for n in ("channels", "streams", "countries", "regions", "blocklist"))
    bloquees = {b["channel"] for b in bloc}
    ouvertes = {c["id"]: c for c in chaines
             if c["id"] not in bloquees
             and not c.get("closed") and not c.get("is_nsfw")}
    a_verifier = []
    for s in flux:
        c = ouvertes.get(s.get("channel"))
        url = s.get("url", "")
        if not c or not url.startswith("https://") or s.get("referrer") or s.get("user_agent"):
            continue
        if any((norm(n), code) in noms for n in [c["name"], *c.get("alt_names", [])] for code in ("", c["country"])):
            candidats.append({"nom": c["name"], "code": c["country"], "url": url})
        elif "sports" in c.get("categories", []) or c["country"] == "SN":
            a_verifier.append((c["name"], c["country"], url))

    valides = []
    for c in candidats:
        c["yt"] = c["url"].startswith("youtube:")
        if c["yt"]:
            ident = direct_youtube(c["url"][8:])
            if not ident:
                print("Pas en direct (ou intégration interdite) :", c["nom"])
                continue
            c["url"] = EMBED.format(ident)
        valides.append(c)
    candidats = valides
    # Les pages officielles (autres que .m3u8) sont gardées telles quelles
    for c in candidats:
        c["page"] = not c["yt"] and ".m3u8" not in c["url"]
    with ThreadPoolExecutor(20) as ex:
        ok = list(ex.map(lambda c: c["page"] or c["yt"] or fonctionne(c["url"]), candidats))
    final = {}
    for c, bon in zip(candidats, ok):
        if bon:
            final.setdefault((norm(c["nom"]), c["code"]), c)

    infos = {p["code"]: p for p in pays}
    nb = {}
    for c in final.values():
        nb[c["code"]] = nb.get(c["code"], 0) + 1
    for c in final.values():
        p = infos.get(c["code"], {})
        cont = next((FR[r["name"]] for r in regions if r["name"] in FR and c["code"] in r["countries"]), "International")
        c["pays"] = p.get("name", "International")
        c["groupe"] = f'{p.get("flag", "")} {c["pays"]}' if nb[c["code"]] >= SEUIL_PAYS else cont

    if not final:
        sys.exit("Aucune chaîne valide : l'ancien chaines.json est conservé.")
    liste = sorted(final.values(), key=lambda c: (c["code"] != "SN", c["groupe"], c["nom"]))
    json.dump(liste, open("chaines.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with ThreadPoolExecutor(20) as ex:
        bons = list(ex.map(lambda t: fonctionne(t[2]), a_verifier))
    propositions = sorted(" | ".join(t) for t, b in zip(a_verifier, bons) if b)
    open("a_verifier.txt", "w", encoding="utf-8").write("\n".join(propositions))
    a_verifier = propositions
    print(f"{len(liste)} chaînes publiées, {len(a_verifier)} liens à vérifier.")

if __name__ == "__main__":
    main()
