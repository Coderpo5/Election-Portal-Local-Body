"""Client for the Kerala SEC TREND results service (trend.sec.kerala.gov.in).

The TREND site loads its data from two POST endpoints that return JSON arrays.
Row layouts (as used by the site's own stateview2.js):

stateView2_ajax.php  _p=sv2 _l=WW
    total   : [district_code, G, B, D, M, C]           (ward counts per type)
    payload : [district_code, district_name, front, G, B, D, M, C, total]

stateView2_ajax.php  _p=dv _l=<P|B|D|C> _d=<district_code> _s=L
    payload : [lb_code, lb_name, total_wards, majority_mark, ...front tallies]

lb_ajax2.php  _p=wv _w=<lb_code> _t=<P|B|D|C> _s=L
    payload : [ward_code, front, lead_serial, lead_name, lead_votes, ward_name,
               declared('Y'), runner_serial, "<serial> - <runner_name>", runner_votes]

lb_ajax2.php  _p=can _w=<ward_code> _t=<P|B|D|C> _s=L
    payload : [party, serial, prefix, name, votes, rank, declared('Y')]
"""

import threading
import time

import requests

# Local body code prefix -> the "_t" ward type the TREND endpoints expect.
LB_PREFIX_TO_WARD_TYPE = {'G': 'P', 'B': 'B', 'D': 'D', 'M': 'C', 'C': 'C'}
# District-view "_l" values; 'C' returns municipalities and corporations together.
DISTRICT_VIEW_TYPES = ['P', 'B', 'D', 'C']


class TrendError(Exception):
    pass


class CaptchaRequired(TrendError):
    """The service asked for a captcha (rate limiting); stop and retry later."""


class TrendClient:
    def __init__(self, base_url, timeout=30, retries=3, delay=0.0):
        self.base_url = base_url.rstrip('/') + '/'
        self.timeout = timeout
        self.retries = retries
        self.delay = delay
        self._local = threading.local()

    def _session(self):
        sess = getattr(self._local, 'session', None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({
                'User-Agent': 'Mozilla/5.0 (local-body-results-importer)',
                'X-Requested-With': 'XMLHttpRequest',
                'Referer': self.base_url.rsplit('includes/', 1)[0],
            })
            self._local.session = sess
        return sess

    def _post(self, script, data):
        last_exc = None
        for attempt in range(1, self.retries + 1):
            try:
                resp = self._session().post(self.base_url + script, data=data, timeout=self.timeout)
                resp.raise_for_status()
                body = resp.text.strip()
                if self.delay:
                    time.sleep(self.delay)
                if not body:
                    # The service answers unknown parameters with blank lines.
                    return None
                payload = resp.json()
                rls = (payload.get('mdata') or {}).get('rls')
                if rls == 'RELOAD':
                    raise CaptchaRequired('TREND asked for a captcha; try again later or lower --workers.')
                return payload
            except CaptchaRequired:
                raise
            except (requests.RequestException, ValueError) as exc:
                last_exc = exc
                time.sleep(min(2 ** attempt, 10))
        raise TrendError(f'{script} {data} failed after {self.retries} attempts: {last_exc}')

    # -- endpoints ---------------------------------------------------------

    def state_view(self):
        return self._post('stateView2_ajax.php', {'_p': 'sv2', '_l': 'WW'})

    def district_view(self, district_code, view_type):
        return self._post('stateView2_ajax.php', {
            '_p': 'dv', '_l': view_type, '_d': district_code, '_s': 'L',
        })

    def ward_view(self, lb_code):
        return self._post('lb_ajax2.php', {
            '_p': 'wv', '_w': lb_code, '_t': LB_PREFIX_TO_WARD_TYPE[lb_code[0]], '_s': 'L',
        })

    def candidate_view(self, ward_code):
        return self._post('lb_ajax2.php', {
            '_p': 'can', '_w': ward_code, '_t': LB_PREFIX_TO_WARD_TYPE[ward_code[0]], '_s': 'L',
        })


def to_int(value, default=0):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def clean(value):
    return ' '.join(str(value or '').split())


def strip_serial(value):
    """'3 - Name' -> 'Name'."""
    text = clean(value)
    head, sep, tail = text.partition(' - ')
    return tail if sep and head.isdigit() else text
