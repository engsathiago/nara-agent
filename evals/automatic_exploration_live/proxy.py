"""Transparent local-only recording proxy with explicitly experimental request quotas."""

from contextlib import contextmanager
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time


CAPTURE = 1048576
CHAT_PATHS = {'/v1/chat/completions', '/api/chat', '/api/generate', '/v1/completions', '/v1/responses'}
READ_PATHS = {'/api/show', '/api/tags', '/v1/models', '/api/version'}


class Budget:
    def __init__(self, models, path, deadline_seconds=900):
        self.models, self.path = set(models), path
        self.deadline = time.monotonic() + deadline_seconds
        self.lock = threading.Lock()
        self.active, self.total, self.counts, self.fatal = None, 0, {}, None
        self.records, self.lifecycle = [], []

    def observe(self, hook):
        identity = hook['execution']['identity']['worker_id']
        with self.lock:
            self.lifecycle.append({'phase': hook['phase'], 'worker_id': identity,
                                   'model': hook['model'], 'monotonic': time.monotonic()})
            if hook['phase'] == 'start':
                if self.active is not None:
                    self.fatal = 'overlapping_native_worker_starts'
                    raise ValueError('Real pilot requires sequential workers')
                self.active = {'worker_id': identity, 'model': hook['model']}
            elif hook['phase'] == 'stop' and self.active and self.active['worker_id'] == identity:
                self.active = None

    def admit(self, path, body):
        with self.lock:
            active_worker = self.active['worker_id'] if self.active else None
            if self.fatal:
                return active_worker, self.fatal
            if time.monotonic() >= self.deadline:
                return active_worker, 'experiment_deadline'
            if path not in CHAT_PATHS | READ_PATHS:
                return None, 'unsupported_proxy_path'
            if path not in CHAT_PATHS:
                return None, None
            model = json.loads(body).get('model')
            if model not in self.models or not self.active or model != self.active['model']:
                self.fatal = 'unbound_or_unapproved_model_request'
                return None, self.fatal
            worker = self.active['worker_id']
            if time.monotonic() >= self.deadline:
                return worker, 'experiment_deadline'
            if self.total >= 12 or self.counts.get(worker, 0) >= 2:
                return worker, 'experimental_chat_quota'
            self.total += 1
            self.counts[worker] = self.counts.get(worker, 0) + 1
            return worker, None

    def save(self, record):
        with self.lock:
            self.records.append(record)
            with self.path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + '\n')


def _metadata(record, budget):
    if record['path'] != '/api/show' or record.get('status') != 200 or record.get('response_truncated'):
        return
    try:
        value = json.loads(record['response'])
    except json.JSONDecodeError:
        budget.fatal = 'invalid_local_model_metadata'
        return
    if value.get('remote_host') or value.get('remote_model'):
        budget.fatal = 'endpoint_reports_remote_model'


@contextmanager
def recording_proxy(budget):
    from agent.memory_provider import spawn_context_thread

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            self.forward()

        def do_POST(self):
            self.forward()

        def reject(self, reason):
            encoded = json.dumps({'error': {'type': 'experiment_transport_limit', 'message': reason}}).encode()
            self.send_response(400)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
            return encoded

        def forward(self):
            size = int(self.headers.get('Content-Length', '0'))
            if size > CAPTURE:
                self.reject('experimental_request_capture_bound')
                return
            body = self.rfile.read(size)
            started = time.monotonic()
            record = {'method': self.command, 'path': self.path, 'request': body.decode('utf-8'),
                      'request_sha256': hashlib.sha256(body).hexdigest(), 'request_bytes': len(body),
                      'started_monotonic': started, 'upstream_forwarded': False}
            worker, denial = budget.admit(self.path, body)
            record['worker_id'] = worker
            if denial:
                response = self.reject(denial)
                record.update(status=400, experimental_refusal=denial, response=response.decode(), response_bytes=len(response))
                budget.save(record)
                return
            remaining = max(0.01, budget.deadline - time.monotonic())
            connection = http.client.HTTPConnection('127.0.0.1', 11434, timeout=min(110, remaining))
            captured, total, digest = bytearray(), 0, hashlib.sha256()
            try:
                headers = {key: value for key, value in self.headers.items()
                           if key.lower() not in {'host', 'connection', 'transfer-encoding'}}
                connection.request(self.command, self.path, body=body or None, headers=headers)
                record['upstream_forwarded'] = True
                if connection.sock is not None:
                    connection.sock.settimeout(max(0.01, min(110, budget.deadline - time.monotonic())))
                response = connection.getresponse()
                record.update(status=response.status, headers_seconds=time.monotonic() - started)
                self.send_response(response.status)
                for key, value in response.getheaders():
                    if key.lower() not in {'connection', 'transfer-encoding', 'content-length'}:
                        self.send_header(key, value)
                self.send_header('Connection', 'close')
                self.end_headers()
                self.close_connection = True
                while response.fp is not None:
                    remaining = budget.deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError('Experimental whole-run deadline')
                    response.fp.raw._sock.settimeout(min(110, remaining))
                    chunk = response.read1(8192)
                    if not chunk:
                        break
                    captured.extend(chunk[:max(0, CAPTURE - len(captured))])
                    total += len(chunk)
                    digest.update(chunk)
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (OSError, http.client.HTTPException) as exc:
                record['transport_error'] = type(exc).__name__
                self.close_connection = True
            finally:
                connection.close()
                record.update(elapsed_seconds=time.monotonic() - started, response=captured.decode('utf-8', errors='replace'),
                              response_bytes=total, response_sha256=digest.hexdigest(), response_truncated=total > CAPTURE)
                _metadata(record, budget)
                budget.save(record)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = spawn_context_thread(server.serve_forever, name='automatic-exploration-real-proxy')
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}/v1'
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
