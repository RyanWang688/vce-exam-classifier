"""In-process network guard for OMNIVISION candidate runs on protected documents.

Import this before any third-party package. Every outbound socket connection that is not loopback raises, so a
candidate cannot send telemetry or call a remote parsing service. Offline flags are set for the HF / ModelScope /
PaddleX model hubs. Weights must already be on disk (downloaded beforehand on synthetic AB1 pages only)."""
import os, socket

for k, v in {'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1', 'HF_DATASETS_OFFLINE': '1', 'MODELSCOPE_OFFLINE': '1',
             'PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK': 'True', 'DO_NOT_TRACK': '1', 'MINERU_TELEMETRY': '0',
             'USE_HUB_KERNELS': 'NO', 'TRUST_REMOTE_CODE': '0', 'HTTP_PROXY': 'http://127.0.0.1:9', 'HTTPS_PROXY': 'http://127.0.0.1:9', 'NO_PROXY': '127.0.0.1,localhost'}.items():
    os.environ[k] = v

BLOCKED = []
_LOOP = ('127.', '::1', 'localhost')


def _ok(addr):
    host = addr[0] if isinstance(addr, tuple) else str(addr)
    return isinstance(host, str) and host.startswith(_LOOP)


_connect, _connect_ex, _cc = socket.socket.connect, socket.socket.connect_ex, socket.create_connection


def connect(self, addr):
    if self.family in (socket.AF_INET, socket.AF_INET6) and not _ok(addr):
        BLOCKED.append(str(addr)); raise OSError('OMNIVISION netguard: outbound connection blocked to %r' % (addr,))
    return _connect(self, addr)


def connect_ex(self, addr):
    if self.family in (socket.AF_INET, socket.AF_INET6) and not _ok(addr):
        BLOCKED.append(str(addr)); return 111
    return _connect_ex(self, addr)


def create_connection(address=None, *a, **k):
    addr = address if address is not None else k.pop('addr', None)
    if not _ok(addr):
        BLOCKED.append(str(addr)); raise OSError('OMNIVISION netguard: outbound connection blocked to %r' % (addr,))
    return _cc(addr, *a, **k)


socket.socket.connect, socket.socket.connect_ex, socket.create_connection = connect, connect_ex, create_connection


def selftest():
    try:
        socket.create_connection(('93.184.216.34', 80), timeout=2); return False
    except OSError as e:
        return 'netguard' in str(e)
