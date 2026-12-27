"""Read-only capability probe for a genuine non-elevated Windows token.

No process is launched, no token is changed, no account or registry key is opened.
Only the current process token is queried; its linked token is queried only if the
current token is demonstrably Full/elevated. Never obtain a limited token's full
counterpart. No token identity/SID or handles are printed or persisted.
"""
import ctypes as C
from ctypes import wintypes as W
import json
import os

TOKEN_QUERY = 0x0008
TOKEN_USER, TOKEN_GROUPS, TOKEN_TYPE = 1, 2, 8
TOKEN_ELEVATION_TYPE, TOKEN_LINKED_TOKEN, TOKEN_ELEVATION = 18, 19, 20
TOKEN_INTEGRITY_LEVEL = 25
ELEVATION_DEFAULT, ELEVATION_FULL, ELEVATION_LIMITED = 1, 2, 3
SE_GROUP_ENABLED, SE_GROUP_USE_FOR_DENY_ONLY = 0x4, 0x10
ERROR_INSUFFICIENT_BUFFER = 122


class SidAndAttributes(C.Structure):
    _fields_ = [('sid', W.LPVOID), ('attributes', W.DWORD)]


class TokenGroupsHeader(C.Structure):
    _fields_ = [('count', W.DWORD), ('first', SidAndAttributes)]


def classify(state):
    """Standard session semantics are stricter than merely !IsInRole(Admin)."""
    return (state['type'] == 1 and state['elevated'] == 0
            and state['integrity'] == 0x2000 and not state['admin_enabled']
            and state['elevation_type'] in (ELEVATION_DEFAULT, ELEVATION_LIMITED))


class Probe:
    def __init__(self):
        self.a = C.WinDLL('advapi32', use_last_error=True)
        self.k = C.WinDLL('kernel32', use_last_error=True)
        self._bind(self.k, 'GetCurrentProcess', [], W.HANDLE)
        self._bind(self.k, 'CloseHandle', [W.HANDLE], W.BOOL)
        self._bind(self.a, 'OpenProcessToken', [W.HANDLE, W.DWORD, C.POINTER(W.HANDLE)], W.BOOL)
        self._bind(self.a, 'GetTokenInformation', [W.HANDLE, W.DWORD, W.LPVOID, W.DWORD, C.POINTER(W.DWORD)], W.BOOL)
        self._bind(self.a, 'CreateWellKnownSid', [W.DWORD, W.LPVOID, W.LPVOID, C.POINTER(W.DWORD)], W.BOOL)
        self._bind(self.a, 'EqualSid', [W.LPVOID, W.LPVOID], W.BOOL)
        self._bind(self.a, 'GetSidSubAuthorityCount', [W.LPVOID], C.POINTER(C.c_ubyte))
        self._bind(self.a, 'GetSidSubAuthority', [W.LPVOID, W.DWORD], C.POINTER(W.DWORD))
        # WinBuiltinAdministratorsSid = 26. No account lookup or credentials.
        self.admin = C.create_string_buffer(68)  # SECURITY_MAX_SID_SIZE
        size = W.DWORD(C.sizeof(self.admin))
        self.check(self.a.CreateWellKnownSid(26, None, self.admin, C.byref(size)))

    @staticmethod
    def _bind(dll, name, args, result):
        f = getattr(dll, name)
        f.argtypes, f.restype = args, result

    @staticmethod
    def check(ok):
        if not ok:
            raise OSError(C.get_last_error(), 'read-only token capability query failed')

    def info(self, token, kind):
        n = W.DWORD(0)
        if self.a.GetTokenInformation(token, kind, None, 0, C.byref(n)):
            raise RuntimeError('unexpected zero-size token information')
        if C.get_last_error() != ERROR_INSUFFICIENT_BUFFER or not (0 < n.value <= 1_048_576):
            raise OSError(C.get_last_error(), 'token information unavailable')
        b = C.create_string_buffer(n.value)
        self.check(self.a.GetTokenInformation(token, kind, b, C.sizeof(b), C.byref(n)))
        return b

    def number(self, token, kind):
        return W.DWORD.from_buffer_copy(self.info(token, kind)).value

    def state(self, token):
        groups = self.info(token, TOKEN_GROUPS)
        count = W.DWORD.from_buffer_copy(groups).value
        start = TokenGroupsHeader.first.offset
        if start + count * C.sizeof(SidAndAttributes) > C.sizeof(groups):
            raise RuntimeError('invalid token group output')
        admin_enabled, admin_present = False, False
        for i in range(count):
            g = SidAndAttributes.from_buffer_copy(groups, start + i * C.sizeof(SidAndAttributes))
            if self.a.EqualSid(g.sid, self.admin):
                admin_present = True
                admin_enabled |= bool(g.attributes & SE_GROUP_ENABLED and not g.attributes & SE_GROUP_USE_FOR_DENY_ONLY)
        level = self.info(token, TOKEN_INTEGRITY_LEVEL)
        label = SidAndAttributes.from_buffer_copy(level)
        n = self.a.GetSidSubAuthorityCount(label.sid).contents.value
        if not n:
            raise RuntimeError('integrity label unavailable')
        integrity = self.a.GetSidSubAuthority(label.sid, n - 1).contents.value
        return {'type': self.number(token, TOKEN_TYPE), 'elevated': self.number(token, TOKEN_ELEVATION),
                'elevation_type': self.number(token, TOKEN_ELEVATION_TYPE), 'integrity': integrity,
                'admin_present': admin_present, 'admin_enabled': admin_enabled}

    def same_user(self, left, right):
        a, b = self.info(left, TOKEN_USER), self.info(right, TOKEN_USER)
        return bool(self.a.EqualSid(SidAndAttributes.from_buffer_copy(a).sid,
                                    SidAndAttributes.from_buffer_copy(b).sid))

    def run(self):
        current = W.HANDLE()
        self.check(self.a.OpenProcessToken(self.k.GetCurrentProcess(), TOKEN_QUERY, C.byref(current)))
        try:
            state = self.state(current)
            if classify(state):
                return {'current': state, 'result': 'current token is non-elevated; use ordinary harness'}
            if state['elevation_type'] != ELEVATION_FULL or not state['elevated'] or not state['admin_enabled']:
                return {'current': state, 'result': 'no verified full elevated UAC token; do not query linked token; VM gate'}
            # Only this branch can obtain the OS-issued LIMITED counterpart.
            linked = W.HANDLE.from_buffer_copy(self.info(current, TOKEN_LINKED_TOKEN))
            if not linked.value:
                raise RuntimeError('no linked token handle')
            try:
                ls = self.state(linked)
                same = self.same_user(current, linked)
                eligible = classify(ls) and ls['elevation_type'] == ELEVATION_LIMITED and same
                return {'current': state, 'linked': ls, 'same_user': same,
                        'result': 'genuine linked limited token available; separate launch review required' if eligible else 'linked token not verified limited; VM gate'}
            finally:
                self.check(self.k.CloseHandle(linked))
        finally:
            self.check(self.k.CloseHandle(current))


if __name__ == '__main__':
    if os.name != 'nt':
        print(json.dumps({'result': 'Windows only; capability unverified'}))
    else:
        try:
            print(json.dumps(Probe().run(), indent=2))
        except (OSError, RuntimeError) as exc:
            print(json.dumps({'result': 'token capability unavailable; VM gate', 'error': str(exc)}))
            raise SystemExit(1)
