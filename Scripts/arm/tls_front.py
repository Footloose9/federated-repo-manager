"""TLS front (R319): stdlib TLS reverse proxy on 0.0.0.0:443 -> cloak 127.0.0.1:18093.
Terminates HTTPS with the Let's Encrypt wildcard cert (*.ubiquityforge.duckdns.org) and forwards each
request (method/path/Host preserved) to the default-deceive cloak; the cloak adjudicates and sends
uninvited traffic to the maze.  No dependency, no logging of bodies; single-shot connections."""
import socket, ssl, threading, sys
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima") if False else Path(r"C:\Users\iamhu\FabricaUltima")
CERT = ROOT / "engine_state" / "tls" / "ubiquityforge.duckdns.org.crt"
KEY = ROOT / "engine_state" / "tls" / "ubiquityforge.duckdns.org.key"
BACKEND = ("127.0.0.1", 18093)

def _handle(conn):
    try:
        f = conn.makefile("rb")
        head = b""
        while True:
            line = f.readline()
            if not line: break
            head += line
            if line in (b"\r\n", b"\n"): break
        if not head: return
        cl = 0
        for h in head.split(b"\r\n"):
            if h.lower().startswith(b"content-length:"):
                try: cl = int(h.split(b":", 1)[1])
                except ValueError: cl = 0
        body = f.read(cl) if cl > 0 else b""
        out = [l for l in head.split(b"\r\n")[:-2] if not l.lower().startswith(b"connection:")]
        req = b"\r\n".join(out + [b"Connection: close", b"", b""]) + body
        up = socket.create_connection(BACKEND, timeout=25); up.sendall(req)
        while True:
            chunk = up.recv(65536)
            if not chunk: break
            conn.sendall(chunk)
        up.close()
    except Exception:
        pass
    finally:
        try: conn.close()
        except Exception: pass

def main():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(str(CERT), str(KEY))
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", 443)); srv.listen(64)
    print("tls_front listening on 0.0.0.0:443 -> 127.0.0.1:18093", flush=True)
    while True:
        c, _ = srv.accept()
        try:
            t = ctx.wrap_socket(c, server_side=True); threading.Thread(target=_handle, args=(t,), daemon=True).start()
        except Exception:
            try: c.close()
            except Exception: pass

if __name__ == "__main__":
    import os
    main()
