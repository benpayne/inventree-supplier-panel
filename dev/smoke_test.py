#!/usr/bin/env python3
"""Smoke test for the supplier-panel plugin against the throwaway server from dev/test-server.sh.

    python3 -I dev/smoke_test.py

Checks that the plugin loads, then imports real DigiKey parts through the plugin's endpoint with an
API token (as the parts-skills scripts do) and verifies what was created. Needs DigiKey API app
credentials: DIGIKEY_CLIENT_ID / DIGIKEY_CLIENT_SECRET, or ~/.config/digikey/credentials.json.
Only for the local test server: it changes settings and creates records.
"""
import base64, json, os, sys, urllib.error, urllib.request

URL = os.environ.get('TEST_INVENTREE_URL', 'http://127.0.0.1:18000')
ADMIN = ('admin', 'localtest123')
failures = []


def call(method, path, body=None, token=None, auth=None):
    h = {'Accept': 'application/json'}
    if token:
        h['Authorization'] = f'Token {token}'
    if auth:
        h['Authorization'] = 'Basic ' + base64.b64encode(':'.join(auth).encode()).decode()
    data = None
    if body is not None:
        data, h['Content-Type'] = json.dumps(body).encode(), 'application/json'
    req = urllib.request.Request(URL + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw[:1] in (b'{', b'[') else raw.decode())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw.decode(errors='replace')[:300]


def check(ok, what):
    print(('PASS ' if ok else 'FAIL ') + what)
    if not ok:
        failures.append(what)


def results(x):
    return x['results'] if isinstance(x, dict) and 'results' in x else x


def main():
    st, tok = call('GET', '/api/user/token/?name=smoke-test', auth=ADMIN)
    assert st == 200, (st, tok)
    T = tok['token']
    api = lambda m, p, b=None: call(m, '/api' + p, b, token=T)  # noqa: E731

    # --- plugin loads and is reachable
    st, status = api('GET', '/plugins/status/')
    errs = [e for e in status.get('registry_errors', []) if 'supplier_panel' in e.get('name', '')]
    check(not errs, f'plugin loads without registry errors {errs[:1]}')
    api('PATCH', '/settings/global/ENABLE_PLUGINS_URL/', {'value': True})
    api('PATCH', '/settings/global/INVENTREE_DEFAULT_CURRENCY/', {'value': 'USD'})
    api('PATCH', '/plugins/suppliercart/activate/', {'active': True})
    import time
    for _ in range(30):                    # activation reloads the plugin registry in the background
        st, plug = api('GET', '/plugins/suppliercart/')
        if 'urls' in (plug.get('mixins') or {}):
            break
        time.sleep(2)
    check(plug.get('active') and 'urls' in (plug.get('mixins') or {}), f"plugin active with URL mixin {list(plug.get('mixins') or {})}")

    # --- fixtures: supplier, categories, an existing manufacturer under another spelling, mapped templates
    def ensure(path, name, body):
        st, found = api('GET', f'{path}?search={urllib.request.quote(name)}')
        for x in results(found):
            if x['name'] == name:
                return x
        st, x = api('POST', path, {'name': name, **body})
        assert st in (200, 201), (path, st, x)
        return x
    dk = ensure('/company/', 'Digikey', {'is_supplier': True, 'is_manufacturer': False, 'currency': 'USD'})
    ic = ensure('/part/category/', 'Integrated Circuits', {})
    conn = ensure('/part/category/', 'Connectors', {})
    nexperia = ensure('/company/', 'Nexperia USA', {'is_supplier': False, 'is_manufacturer': False})
    ensure('/company/', 'CUI Devices', {'is_supplier': False, 'is_manufacturer': True})
    ensure('/parameter/template/', 'Package', {'model_type': 'part.part'})

    dkcred = {}
    p = os.path.expanduser('~/.config/digikey/credentials.json')
    if os.path.exists(p):
        dkcred = json.load(open(p))
    cid = os.environ.get('DIGIKEY_CLIENT_ID') or dkcred.get('client_id')
    sec = os.environ.get('DIGIKEY_CLIENT_SECRET') or dkcred.get('client_secret')
    assert cid and sec, 'DigiKey client credentials needed'
    for k, v in [('DIGIKEY_PK', dk['pk']), ('DIGIKEY_CLIENT_ID', cid), ('DIGIKEY_CLIENT_SECRET', sec)]:
        st, r = api('PATCH', f'/plugins/suppliercart/settings/{k}/', {'value': v})
        check(st == 200, f'set plugin setting {k}')

    imp = lambda sku, cat: call('POST', '/plugin/suppliercart/importfullpart.json',  # noqa: E731
                                {'supplier': 'digikey', 'sku': sku, 'category_pk': cat}, token=T)

    # --- auth: no token -> refused; token without CSRF -> accepted
    st, _ = call('POST', '/plugin/suppliercart/importfullpart.json', {'supplier': 'digikey', 'sku': 'x', 'category_pk': 1})
    check(st in (401, 403), f'unauthenticated POST refused ({st})')

    # --- import a part whose manufacturer exists under another spelling
    st, r = imp('1727-6366-1-ND', ic['pk'])
    check(st == 200 and r.get('status') == 'success', f'import 1727-6366-1-ND with API token ({st} {str(r)[:200]})')
    if st != 200:
        return
    part_pk = r['part_pk']
    st, part = api('GET', f'/part/{part_pk}/')
    check(part['link'].startswith('http'), f"datasheet link set ({part['link'][:60]})")
    check(bool(part.get('image')), 'photo uploaded')
    st, mps = api('GET', f'/company/part/manufacturer/?part={part_pk}')
    mps = results(mps)
    check(len(mps) == 1 and mps[0]['manufacturer'] == nexperia['pk'],
          f"manufacturer reused existing 'Nexperia USA' ({[m['manufacturer'] for m in mps]})")
    st, nx = api('GET', f"/company/{nexperia['pk']}/")
    check(nx['is_manufacturer'], 'existing company flagged as manufacturer')
    st, comps = api('GET', '/company/?search=Nexperia')
    check(len(results(comps)) == 1, f"no duplicate Nexperia company ({[c['name'] for c in results(comps)]})")
    st, params = api('GET', f'/parameter/?model_type=part.part&model_id={part_pk}')
    names = {x['template_detail']['name']: x['data'] for x in results(params)}
    check('Package' in names and 'HTSUS' in names, f'mapped parameters and HTSUS set ({names})')
    check(len(names) <= 3, f'unmapped DigiKey parameters not imported by default ({len(names)} parameters)')
    st, sps = api('GET', f"/company/part/?part={part_pk}&supplier={dk['pk']}")
    sp = results(sps)[0]
    st, pbs = api('GET', f"/company/price-break/?part={sp['pk']}")
    n_breaks = len(results(pbs))
    check(n_breaks > 0, f'{n_breaks} price breaks')

    # --- import again: nothing duplicated
    st, r2 = imp('1727-6366-1-ND', ic['pk'])
    r2 = r2 if isinstance(r2, dict) else {'error': f'HTTP {st}'}
    st, pbs = api('GET', f"/company/price-break/?part={sp['pk']}")
    check(r2.get('part_pk') == part_pk, 're-import reuses the part')
    check(len(results(pbs)) == n_breaks, f're-import replaces price breaks ({len(results(pbs))} vs {n_breaks})')

    # --- manufacturer name mapping (Same Sky -> CUI Devices)
    st, r3 = imp('102-4001-ND', conn['pk'])
    r3 = r3 if isinstance(r3, dict) else {'error': f'HTTP {st}'}
    check(r3.get('manufacturer_name') == 'CUI Devices', f"Same Sky mapped to CUI Devices ({r3.get('manufacturer_name')})")

    print(f"\n{'ALL PASSED' if not failures else str(len(failures)) + ' FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
