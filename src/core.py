import time
from xml.etree.ElementTree import ParseError

import requests
from defusedxml import ElementTree as ET

MAX_XML_CHARS = 20_000_000
MAX_BYTES = 40_000_000
DEFAULT_UA = 'ApifySecFilingsTool/0.1 (set-your-contact@example.com)'
SUBMISSIONS = 'https://data.sec.gov/submissions/CIK{cik10}.json'
ARCHIVE = 'https://www.sec.gov/Archives/edgar/data'
MODES = ('holdings13f', 'insiderTrades')

COMMON = ['status', 'message', 'cik', 'accessionNumber', 'form', 'filingDate', 'reportDate', 'filingUrl']
FIELDS = {
    'holdings13f': COMMON + [
        'nameOfIssuer', 'titleOfClass', 'cusip', 'figi', 'valueReported', 'shares', 'sharesType',
        'putCall', 'investmentDiscretion', 'votingSole', 'votingShared', 'votingNone',
    ],
    'insiderTrades': COMMON + [
        'issuerCik', 'issuerName', 'issuerSymbol', 'ownerName', 'ownerIsDirector', 'ownerIsOfficer',
        'ownerIsTenPercentOwner', 'ownerTitle', 'isDerivative', 'securityTitle', 'transactionDate',
        'transactionCode', 'transactionCodeMeaning', 'shares', 'pricePerShare', 'acquiredDisposed',
        'transactionValueUsd', 'sharesOwnedAfter', 'ownership',
    ],
}
CODES = {
    'P': 'Open-market purchase',
    'S': 'Open-market sale',
    'A': 'Grant or award',
    'D': 'Disposition to issuer',
    'F': 'Tax withholding payment',
    'M': 'Option exercise or conversion',
    'G': 'Gift',
    'C': 'Conversion of derivative',
    'X': 'Exercise of in-the-money option',
    'J': 'Other acquisition or disposition',
}


class _NotFound(Exception):
    pass


class _Fetch(Exception):
    pass


def _blank(mode, status, message=None, meta=None):
    row = {k: None for k in FIELDS[mode]}
    row.update(meta or {})
    row['status'] = status
    row['message'] = message
    return row


def _local(tag):
    return tag.rsplit('}', 1)[-1] if isinstance(tag, str) else ''


def _find(el, path):
    cur = el
    for name in path.split('/'):
        nxt = None
        for ch in cur:
            if _local(ch.tag) == name:
                nxt = ch
                break
        if nxt is None:
            return None
        cur = nxt
    return cur


def _text(el, path):
    if el is None:
        return None
    n = _find(el, path)
    if n is None or n.text is None:
        return None
    t = n.text.strip()
    return t if t else None


def _num(s):
    if s is None:
        return None
    try:
        f = float(s.replace(',', ''))
    except ValueError:
        return None
    if f != f or f in (float('inf'), float('-inf')):
        return None
    return int(f) if f.is_integer() else f


def _flag(s):
    return s is not None and s.strip().lower() in ('1', 'true')


def _load(raw):
    try:
        return ET.fromstring(raw)
    except ParseError as e:
        raise ValueError('XML could not be parsed: %s' % e)


def _parse_13f(raw, meta):
    root = _load(raw)
    rows = []
    for el in root.iter():
        if _local(el.tag) != 'infoTable':
            continue
        row = _blank('holdings13f', 'ok', None, meta)
        row.update({
            'nameOfIssuer': _text(el, 'nameOfIssuer'),
            'titleOfClass': _text(el, 'titleOfClass'),
            'cusip': _text(el, 'cusip'),
            'figi': _text(el, 'figi'),
            'valueReported': _num(_text(el, 'value')),
            'shares': _num(_text(el, 'shrsOrPrnAmt/sshPrnamt')),
            'sharesType': _text(el, 'shrsOrPrnAmt/sshPrnamtType'),
            'putCall': _text(el, 'putCall'),
            'investmentDiscretion': _text(el, 'investmentDiscretion'),
            'votingSole': _num(_text(el, 'votingAuthority/Sole')),
            'votingShared': _num(_text(el, 'votingAuthority/Shared')),
            'votingNone': _num(_text(el, 'votingAuthority/None')),
        })
        rows.append(row)
    if not rows:
        rows = [_blank('holdings13f', 'not_found', 'No infoTable entries found in the XML', meta)]
    return rows


def _parse_form4(raw, meta):
    root = _load(raw)
    owners = [n for n in root if _local(n.tag) == 'reportingOwner']
    names = [_text(o, 'reportingOwnerId/rptOwnerName') for o in owners]
    names = [n for n in names if n]
    titles = [_text(o, 'reportingOwnerRelationship/officerTitle') for o in owners]
    titles = [t for t in titles if t]
    base = dict(meta)
    base.update({
        'form': _text(root, 'documentType') or meta.get('form'),
        'reportDate': _text(root, 'periodOfReport') or meta.get('reportDate'),
        'issuerCik': _text(root, 'issuer/issuerCik'),
        'issuerName': _text(root, 'issuer/issuerName'),
        'issuerSymbol': _text(root, 'issuer/issuerTradingSymbol'),
        'ownerName': '; '.join(names) if names else None,
        'ownerIsDirector': any(_flag(_text(o, 'reportingOwnerRelationship/isDirector')) for o in owners),
        'ownerIsOfficer': any(_flag(_text(o, 'reportingOwnerRelationship/isOfficer')) for o in owners),
        'ownerIsTenPercentOwner': any(_flag(_text(o, 'reportingOwnerRelationship/isTenPercentOwner')) for o in owners),
        'ownerTitle': titles[0] if titles else None,
    })
    rows = []
    for table, tname, deriv in (
        ('nonDerivativeTable', 'nonDerivativeTransaction', False),
        ('derivativeTable', 'derivativeTransaction', True),
    ):
        t = _find(root, table)
        if t is None:
            continue
        for tx in t:
            if _local(tx.tag) != tname:
                continue
            shares = _num(_text(tx, 'transactionAmounts/transactionShares/value'))
            price = _num(_text(tx, 'transactionAmounts/transactionPricePerShare/value'))
            code = _text(tx, 'transactionCoding/transactionCode')
            row = _blank('insiderTrades', 'ok', None, base)
            row.update({
                'isDerivative': deriv,
                'securityTitle': _text(tx, 'securityTitle/value'),
                'transactionDate': _text(tx, 'transactionDate/value'),
                'transactionCode': code,
                'transactionCodeMeaning': CODES.get(code) if code else None,
                'shares': shares,
                'pricePerShare': price,
                'acquiredDisposed': _text(tx, 'transactionAmounts/transactionAcquiredDisposedCode/value'),
                'transactionValueUsd': round(shares * price, 2) if shares is not None and price is not None else None,
                'sharesOwnedAfter': _num(_text(tx, 'postTransactionAmounts/sharesOwnedFollowingTransaction/value')),
                'ownership': _text(tx, 'ownershipNature/directOrIndirectOwnership/value'),
            })
            rows.append(row)
    if not rows:
        rows = [_blank('insiderTrades', 'no_transactions', 'The Form 4 XML contains no transaction rows', base)]
    return rows


def _get(sess, url):
    time.sleep(0.15)
    try:
        r = sess.get(url, timeout=30)
    except requests.RequestException as e:
        raise _Fetch('Network error: %s' % type(e).__name__)
    if r.status_code == 404:
        raise _NotFound(url)
    if r.status_code != 200:
        raise _Fetch('SEC returned HTTP %d; not retrying because of SEC fair-access limits' % r.status_code)
    if len(r.content) > MAX_BYTES:
        raise _Fetch('Response too large')
    return r


def _get_json(sess, url):
    r = _get(sess, url)
    try:
        return r.json()
    except ValueError:
        raise _Fetch('SEC returned invalid JSON')


def _at(recent, key, i):
    lst = recent.get(key) or []
    return lst[i] if i < len(lst) and lst[i] else None


def _filing_13f(sess, cik_int, nd, meta):
    idx = _get_json(sess, '%s/%d/%s/index.json' % (ARCHIVE, cik_int, nd))
    items = (idx.get('directory') or {}).get('item') or []
    names = [i.get('name', '') for i in items if isinstance(i, dict)]
    cands = [n for n in names if n.lower().endswith('.xml') and n.lower() != 'primary_doc.xml']
    for n in cands:
        raw = _get(sess, '%s/%d/%s/%s' % (ARCHIVE, cik_int, nd, n)).content
        if b'infoTable' in raw:
            return _parse_13f(raw, meta)
    return [_blank('holdings13f', 'not_found', 'No information table XML found in this filing', meta)]


def _filing_form4(sess, cik_int, nd, primary, meta):
    base = (primary or '').rsplit('/', 1)[-1]
    if not base.lower().endswith('.xml'):
        raise _NotFound(primary)
    raw = _get(sess, '%s/%d/%s/%s' % (ARCHIVE, cik_int, nd, base)).content
    return _parse_form4(raw, meta)


def _live(mode, cik_int, max_filings, max_rows, ua):
    sess = requests.Session()
    sess.headers.update({'User-Agent': ua, 'Accept-Encoding': 'gzip, deflate'})
    base_meta = {'cik': str(cik_int)}
    try:
        subs = _get_json(sess, SUBMISSIONS.format(cik10='%010d' % cik_int))
    except _NotFound:
        return [_blank(mode, 'not_found', 'No SEC filer found for CIK %d' % cik_int, base_meta)]
    except _Fetch as e:
        return [_blank(mode, 'fetch_failed', str(e), base_meta)]
    recent = (subs.get('filings') or {}).get('recent') or {}
    wanted = '13F-HR' if mode == 'holdings13f' else '4'
    picks = []
    for i, form in enumerate(recent.get('form') or []):
        if form == wanted:
            picks.append(i)
        if len(picks) >= max_filings:
            break
    if not picks:
        return [_blank(mode, 'not_found', 'No recent %s filings found for CIK %d' % (wanted, cik_int), base_meta)]
    rows = []
    for i in picks:
        acc = _at(recent, 'accessionNumber', i)
        if not acc:
            continue
        nd = acc.replace('-', '')
        meta = {
            'cik': str(cik_int),
            'accessionNumber': acc,
            'form': wanted,
            'filingDate': _at(recent, 'filingDate', i),
            'reportDate': _at(recent, 'reportDate', i),
            'filingUrl': '%s/%d/%s/' % (ARCHIVE, cik_int, nd),
        }
        try:
            if mode == 'holdings13f':
                new = _filing_13f(sess, cik_int, nd, meta)
            else:
                new = _filing_form4(sess, cik_int, nd, _at(recent, 'primaryDocument', i), meta)
        except _NotFound:
            new = [_blank(mode, 'not_found', 'Filing document not found', meta)]
        except _Fetch as e:
            rows.append(_blank(mode, 'fetch_failed', str(e), meta))
            break
        except ValueError as e:
            new = [_blank(mode, 'parse_failed', str(e), meta)]
        rows.extend(new)
        if len(rows) >= max_rows:
            break
    return rows


def _int_opt(data, key, default, lo, hi):
    v = data.get(key)
    if v is None or v == '':
        return default
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError('"%s" must be an integer' % key)
    if v < lo or v > hi:
        raise ValueError('"%s" must be between %d and %d' % (key, lo, hi))
    return v


def _norm_cik(value):
    s = str(value).strip()
    if s.lower().startswith('cik'):
        s = s[3:].strip()
    if not s or not s.isascii() or not s.isdigit() or len(s) > 10 or int(s) == 0:
        raise ValueError('"cik" must be 1 to 10 digits, for example 1067983')
    return int(s)


def run(data: dict) -> list[dict]:
    if not isinstance(data, dict):
        raise ValueError('input must be an object')
    mode = data.get('mode')
    if mode not in MODES:
        raise ValueError('"mode" must be holdings13f or insiderTrades')
    max_filings = _int_opt(data, 'maxFilings', 1, 1, 10)
    max_rows = _int_opt(data, 'maxRows', 1000, 1, 5000)
    ua = data.get('userAgent')
    if ua is None or ua == '':
        ua = DEFAULT_UA
    elif not isinstance(ua, str) or not (8 <= len(ua.strip()) <= 200):
        raise ValueError('"userAgent" must be a string of 8 to 200 characters')
    else:
        ua = ua.strip()
    cik_raw = data.get('cik')
    cik_int = None
    if cik_raw is not None and str(cik_raw).strip() != '':
        cik_int = _norm_cik(cik_raw)
    xml = data.get('xml')
    if xml is not None and not isinstance(xml, str):
        raise ValueError('"xml" must be a string')
    if isinstance(xml, str) and xml.strip():
        if len(xml) > MAX_XML_CHARS:
            raise ValueError('"xml" is longer than %d characters' % MAX_XML_CHARS)
        meta = {'cik': str(cik_int) if cik_int else None}
        raw = xml.strip().encode('utf-8')
        rows = _parse_13f(raw, meta) if mode == 'holdings13f' else _parse_form4(raw, meta)
    else:
        if cik_int is None:
            raise ValueError('provide either "cik" or "xml"')
        rows = _live(mode, cik_int, max_filings, max_rows, ua)
    return rows[:max_rows]
