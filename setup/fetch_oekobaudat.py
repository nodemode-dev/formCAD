#!/usr/bin/env python3
import argparse
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

BASE = "https://www.oekobaudat.de/OEKOBAU.DAT/resource"
NS = {"c": "http://lca.jrc.it/ILCD/Common", "p": "http://lca.jrc.it/ILCD/Process", "f": "http://lca.jrc.it/ILCD/Flow",
      "epd": "http://www.iai.kit.edu/EPD/2013", "mm": "http://www.matml.org/"}
UNITS = {"Mass": "kg", "Volume": "m3", "Area": "m2", "Length": "m", "Number of items": "piece", "Number of pieces": "piece"}
MODULES = ("A1-A3", "C3", "C4", "D")


def get(url: str, cache: str, delay: float) -> str | None:
    import urllib.error

    os.makedirs(cache, exist_ok=True)
    path = os.path.join(cache, re.sub(r"[^A-Za-z0-9_.-]", "_", url[len(BASE):])[:200])
    if os.path.isfile(path):
        return open(path, encoding="utf-8").read()
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "FormCAD data refresh"}), timeout=60) as r:
                text = r.read().decode("utf-8")
            open(path, "w", encoding="utf-8").write(text)
            time.sleep(delay)
            return text
        except urllib.error.HTTPError as err:
            if err.code in (401, 403, 404):
                return None
            time.sleep(2 ** attempt)
        except OSError:
            time.sleep(2 ** attempt)
    raise SystemExit("could not fetch %s" % url)


def text_of(el, path: str, lang: str) -> str:
    for x in el.findall(path, NS):
        if x.get("{http://www.w3.org/XML/1998/namespace}lang") == lang:
            return (x.text or "").strip()
    return ""


def matml(root) -> dict:
    out = {}
    names = {}
    for pd in root.iter("{http://www.matml.org/}PropertyDetails"):
        n = pd.find("mm:Name", NS)
        if n is not None:
            names[pd.get("id")] = (n.text or "").strip()
    for pr in root.iter("{http://www.matml.org/}PropertyData"):
        d = pr.find("mm:Data", NS)
        key = names.get(pr.get("property"), "")
        if d is not None and key:
            try:
                out[key] = float((d.text or "").strip())
            except ValueError:
                pass
    return out


def record(proc_xml: str, flow_xml: str, uuid: str) -> dict | None:
    p = ET.fromstring(proc_xml)
    info = p.find("p:processInformation", NS)
    ver = p.find(".//c:dataSetVersion", NS)
    ref = p.find(".//p:quantitativeReference/p:referenceToReferenceFlow", NS).text.strip()
    ex = next(e for e in p.iter("{http://lca.jrc.it/ILCD/Process}exchange") if e.get("dataSetInternalID") == ref)
    amount = float(ex.find("p:meanAmount", NS).text)
    f = ET.fromstring(flow_xml)
    rp = f.find(".//f:quantitativeReference/f:referenceToReferenceFlowProperty", NS).text.strip()
    unit = None
    for fp in f.iter("{http://lca.jrc.it/ILCD/Flow}flowProperty"):
        if fp.get("dataSetInternalID") == rp:
            unit = UNITS.get(text_of(fp, "f:referenceToFlowPropertyDataSet/c:shortDescription", "en"))
    if unit is None:
        return None
    gwp = {}
    for r in p.iter("{http://lca.jrc.it/ILCD/Process}LCIAResult"):
        name = text_of(r, "p:referenceToLCIAMethodDataSet/c:shortDescription", "en")
        if "GWP-total" in name or name.strip() == "Climate change":
            for a in r.iter("{http://www.iai.kit.edu/EPD/2013}amount"):
                m = a.get("{http://www.iai.kit.edu/EPD/2013}module")
                if m in MODULES and a.text and a.text.strip():
                    gwp[m] = float(a.text)
    if "A1-A3" not in gwp:
        return None
    props = matml(f)
    cls = [c.text for c in info.findall(".//c:classification/c:class", NS)]
    return {"uuid": uuid, "version": ver.text if ver is not None else "", "name_en": text_of(info, "p:dataSetInformation/p:name/p:baseName", "en"),
            "name_de": text_of(info, "p:dataSetInformation/p:name/p:baseName", "de"), "classification": " / ".join(c for c in cls if c),
            "declared_amount": amount, "declared_unit": unit, "gwp_total": gwp,
            "density_kg_m3": props.get("gross density"), "grammage_kg_m2": props.get("grammage"), "layer_thickness_m": props.get("layer thickness"),
            "conversion_to_kg": props.get("conversion factor to 1 kg"),
            "reference_year": (p.findtext(".//c:referenceYear", namespaces=NS) or "").strip(), "valid_until": (p.findtext(".//c:dataSetValidUntil", namespaces=NS) or "").strip(),
            "url": "%s/processes/%s?version=%s" % (BASE, uuid, ver.text if ver is not None else "")}


def main() -> int:
    ap = argparse.ArgumentParser(description="Refresh the bundled generic ÖKOBAUDAT climate table (GWP-total) from the public ÖKOBAUDAT service.")
    ap.add_argument("--stock", default="bca3670a-8dcf-44d0-be1f-0633d9ba1a75", help="data stock uuid (default OBD_2024_III)")
    ap.add_argument("--release", default="OBD_2024_III")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "backend", "app", "data", "lca", "oekobaudat.json"))
    ap.add_argument("--cache", default=os.path.join(os.path.expanduser("~"), ".cache", "formcad-oekobaudat"))
    ap.add_argument("--delay", type=float, default=0.3)
    a = ap.parse_args()
    listing = json.loads(get("%s/datastocks/%s/processes?format=json&pageSize=10000" % (BASE, a.stock), a.cache, a.delay))
    rows, skipped = [], []
    for x in listing["data"]:
        if x.get("subType") != "generic dataset" or any("ecoinvent" in (s.get("name") or "").lower() for s in x.get("dataSources", [])):
            continue
        px = get("%s/processes/%s?format=xml" % (BASE, x["uuid"]), a.cache, a.delay)
        if px is None:
            skipped.append({"uuid": x["uuid"], "reason": "dataset not public"})
            continue
        root = ET.fromstring(px)
        ref = root.find(".//p:quantitativeReference/p:referenceToReferenceFlow", NS).text.strip()
        ex = next(e for e in root.iter("{http://lca.jrc.it/ILCD/Process}exchange") if e.get("dataSetInternalID") == ref)
        fl = ex.find("p:referenceToFlowDataSet", NS)
        fx = get("%s/flows/%s?format=xml" % (BASE, fl.get("refObjectId")), a.cache, a.delay)
        if fx is None:
            skipped.append({"uuid": x["uuid"], "reason": "flow not public"})
            continue
        r = record(px, fx, x["uuid"])
        if r:
            rows.append(r)
        else:
            skipped.append({"uuid": x["uuid"], "reason": "no GWP-total for A1-A3 or no declared unit"})
        print("\r%d datasets, %d skipped" % (len(rows), len(skipped)), end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    rows.sort(key=lambda r: (r["classification"], r["name_de"]))
    out = {"source": "ÖKOBAUDAT, Bundesministerium für Wohnen, Stadtentwicklung und Bauwesen (BMWSB)", "release": a.release, "stock": a.stock,
           "terms": "ÖKOBAUDAT data is provided free of charge; free distribution of unmodified data is permitted provided that the source is named. Values here are copied unchanged from the published datasets; only fields were selected.",
           "indicator": "GWP-total, kg CO2 eq. per declared unit (EN 15804+A2)", "background": "Sphera MLC (generic datasets only; ecoinvent-based datasets excluded)",
           "count": len(rows), "skipped": skipped, "datasets": rows}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("wrote %s: %d datasets" % (a.out, len(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
