"""Read-only LAN status listener (TCP 8791): liveness + presence metadata only."""
import json
import os
import socket
import sys
import threading
import urllib.error
import urllib.request

REPO = r'C:\Users\iamhu\FabricaUltima'
ENGINE = os.path.join(REPO, 'engine_state')
for _p in (REPO, ENGINE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mw_lan_listener as lan  # noqa: E402


def _start():
    srv = lan.make_server('127.0.0.1', 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, srv.server_address[1]


def _get(url, method='GET'):
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=2.0) as r:
            return r.status, json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode('utf-8'))


def test_status_returns_metadata_snapshot():
    srv, port = _start()
    try:
        code, body = _get('http://127.0.0.1:%d/status' % port)
        assert code == 200
        assert body['schema'] == 'mw/lan-status/v1'
        assert body['host'] == 'laptop'
        assert 'presence' in body and 'attestation' in body
        assert set(body['presence']) <= {
            'present', 'strength', 'grant_id', 'age_s', 'ttl_s', 'method',
            'verified_utc', 'reason', 'error'}
    finally:
        srv.shutdown()
        srv.server_close()


def test_root_serves_status_not_a_directory_listing():
    srv, port = _start()
    try:
        code, body = _get('http://127.0.0.1:%d/' % port)
        assert code == 200
        assert body['schema'] == 'mw/lan-status/v1'
        assert 'Directory listing' not in json.dumps(body)
    finally:
        srv.shutdown()
        srv.server_close()


def test_unknown_path_is_404_and_non_get_is_405():
    srv, port = _start()
    try:
        code, body = _get('http://127.0.0.1:%d/engine_state/attestation.json' % port)
        assert code == 404 and body['error'] == 'not_found'
        code, body = _get('http://127.0.0.1:%d/status' % port, method='POST')
        assert code == 405 and body['error'] == 'method_not_allowed'
    finally:
        srv.shutdown()
        srv.server_close()


def test_probe_status_ignores_foreign_servers():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    s.listen(1)
    port = s.getsockname()[1]
    try:
        assert lan.probe_status('127.0.0.1', port, timeout=0.3) is None
    finally:
        s.close()


def test_probe_status_reads_own_listener():
    srv, port = _start()
    try:
        rec = lan.probe_status('127.0.0.1', port, timeout=1.0)
        assert rec is not None and rec['schema'] == 'mw/lan-status/v1'
    finally:
        srv.shutdown()
        srv.server_close()
