"""Renew the router UPnP port mapping for the public decoy entry (R300/R301).

The Fidium/Adtran gateway caps a UPnP lease at 7 days, so a weekly run re-adds the mapping:
external TCP 8080 -> 192.168.40.113:18091 (the cloak).  No router login, no credential stored.
Usage: python -B Scripts/arm/upnp_renew.py [--ext-port 8080 --int-ip 192.168.40.113 --int-port 18091]
"""
from __future__ import annotations
import argparse, json, re, socket, sys, time, urllib.request, xml.etree.ElementTree as ET

def _discover(router):
    msg = (b'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\n'
           b'ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n')
    for target in ((router, 1900), ("239.255.255.250", 1900)):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(4)
        try:
            s.sendto(msg, target); d, _ = s.recvfrom(4096)
            m = re.search(r"LOCATION:\s*(\S+)", d.decode("utf-8", "replace"))
            if m: return m.group(1)
        except Exception: pass
        finally: s.close()
    return None

def renew(ext_port=8080, int_ip="192.168.40.113", int_port=18091, lease=604800,
          desc="fu-cloat-nipio", router="192.168.40.1", timeout=6, proto="TCP"):
    loc = _discover(router)
    if not loc: return {"ok": False, "stage": "ssdp", "error": "no SSDP answer"}
    desc_doc = urllib.request.urlopen(loc, timeout=timeout).read().decode("utf-8", "replace")
    root = ET.fromstring(desc_doc); ns = {"d": "urn:schemas-upnp-org:device-1-0"}
    base = re.search(r"<URLBase>([^<]+)", desc_doc)
    base = base.group(1) if base else loc.rsplit("/", 1)[0]
    svc = None
    for s in root.findall(".//d:service", ns):
        st = s.find("d:serviceType", ns).text
        if st.split(":")[-2] == "WANIPConnection":
            cu = s.find("d:controlURL", ns).text; svc = (st, base.rstrip("/") + (cu if cu.startswith("/") else "/" + cu)); break
    if not svc: return {"ok": False, "stage": "service", "error": "no WANIPConnection service"}
    st, ctl = svc
    def soap(action, inner=""):
        env = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
               's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:%s xmlns:u="%s">%s</u:%s></s:Body></s:Envelope>') % (action, st, inner, action)
        req = urllib.request.Request(ctl, data=env.encode(), headers={"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": '"%s#%s"' % (st, action)})
        return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")
    ext = re.search(r"<NewExternalIPAddress>([^<]*)", soap("GetExternalIPAddress"))
    add = soap("AddPortMapping", "<NewRemoteHost></NewRemoteHost><NewExternalPort>%d</NewExternalPort><NewProtocol>%s</NewProtocol>"
               "<NewInternalPort>%d</NewInternalPort><NewInternalClient>%s</NewInternalClient><NewEnabled>1</NewEnabled>"
               "<NewPortMappingDescription>%s</NewPortMappingDescription><NewLeaseDuration>%d</NewLeaseDuration>"
               % (ext_port, proto, int_port, int_ip, desc, lease))
    spec = soap("GetSpecificPortMappingEntry", "<NewRemoteHost></NewRemoteHost><NewExternalPort>%d</NewExternalPort><NewProtocol>%s</NewProtocol>" % (ext_port, proto))
    entry = {k: v for k, v in re.findall(r"<New(\w+)>([^<]*)</New\1>", spec)}
    ok = ("AddPortMappingResponse" in add or not add.strip()) and entry.get("InternalPort") == str(int_port)
    return {"ok": bool(ok), "external_ip": ext.group(1) if ext else None, "external_port": ext_port,
            "internal": "%s:%s" % (entry.get("InternalClient"), entry.get("InternalPort")),
            "lease_s": entry.get("LeaseDuration"), "desc": entry.get("PortMappingDescription"),
            "renewed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--ext-port", type=int, default=8080)
    ap.add_argument("--int-ip", default="192.168.40.113"); ap.add_argument("--int-port", type=int, default=18091)
    ap.add_argument("--lease", type=int, default=604800); ap.add_argument("--desc", default="fu-cloat-nipio")
    ap.add_argument("--router", default="192.168.40.1"); a = ap.parse_args()
    r1 = renew(a.ext_port, a.int_ip, a.int_port, a.lease, a.desc, a.router, proto="TCP")
    try:
        r1b = renew(443, a.int_ip, 443, a.lease, "fu-https-cloak", a.router, proto="TCP")
    except Exception as exc:
        r1b = {"ok": False, "error": "%s: %s" % (type(exc).__name__, str(exc)[:80])}
    try:
        r2 = renew(4242, "192.168.40.41", 4242, a.lease, "fu-nebula-lighthouse", a.router, proto="UDP")
    except Exception as exc:  # this gateway answers 718 ConflictInMappingEntry for UDP mappings
        r2 = {"ok": False, "stage": "udp_unsupported_by_gateway", "error": "%s: %s" % (type(exc).__name__, str(exc)[:80])}
    print(json.dumps({"web_cloak": r1, "https_cloak_443": r1b, "nebula_lighthouse_udp": r2}))
    sys.exit(0 if (r1.get("ok") and r1b.get("ok")) else 1)
