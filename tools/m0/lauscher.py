#!/usr/bin/env python3
"""Lauscher: minimaler WebSocket-Server für die Erkundung (M0).

Nimmt die Verbindung des Temial an, schreibt alles (HTTP-Request, jeden Frame) als JSONL mit und
beantwortet nur `bind` mit `bindingStatus` (state BOUND). Nur Python-Standardbibliothek.

Wegwerf-Werkzeug: kein Teil der späteren openTemial-Implementierung.

Aufruf:
    python3 tools/m0/lauscher.py --port 8765 --log-dir captures
"""

import argparse
import base64
import hashlib
import itertools
import json
import os
import socket
import struct
import sys
import threading
import time
from datetime import datetime, timezone

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_HEADER = 16 * 1024
MAX_FRAME = 4 * 1024 * 1024

_conn_ids = itertools.count(1)
_log_lock = threading.Lock()
_secrets = set()  # Seriennummern, die in der Konsolenausgabe maskiert werden
_devices = {}  # conn -> {"send": fn, "device_id": str, "peer": str, "since": iso}
_devices_lock = threading.Lock()


def jetzt():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Log:
    def __init__(self, log_dir, mask):
        os.makedirs(log_dir, exist_ok=True)
        name = datetime.now().strftime("lauscher-%Y-%m-%d-%H%M%S.jsonl")
        self.path = os.path.join(log_dir, name)
        self.fh = open(self.path, "a", encoding="utf-8")
        self.mask = mask

    def write(self, conn, peer, direction, kind, data=None, **extra):
        rec = {"ts": jetzt(), "conn": conn, "peer": peer, "dir": direction, "kind": kind}
        if data is not None:
            rec["data"] = data
        rec.update(extra)
        line = json.dumps(rec, ensure_ascii=False)
        with _log_lock:
            self.fh.write(line + "\n")
            self.fh.flush()
            out = line
            if self.mask:
                for s in _secrets:
                    out = out.replace(s, "<SERIAL>")
            if len(out) > 2000:
                out = out[:2000] + " …"
            print(out, flush=True)


def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("Verbindung geschlossen")
        buf += chunk
    return buf


def read_http_request(sock):
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError("Verbindung vor Ende des Headers geschlossen")
        buf += chunk
        if len(buf) > MAX_HEADER:
            raise ValueError("HTTP-Header zu groß")
    head, rest = buf.split(b"\r\n\r\n", 1)
    lines = head.decode("latin-1").split("\r\n")
    headers = []
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers.append((k, v.strip()))
    return lines[0], headers, rest


def build_frame(opcode, payload):
    head = bytes([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack("!H", n)
    else:
        head += bytes([127]) + struct.pack("!Q", n)
    return head + payload


class FrameReader:
    def __init__(self, sock, initial=b""):
        self.sock = sock
        self.buf = initial

    def _take(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("Verbindung geschlossen")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def next(self):
        b1, b2 = self._take(2)
        fin, opcode = bool(b1 & 0x80), b1 & 0x0F
        masked, n = bool(b2 & 0x80), b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", self._take(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self._take(8))[0]
        if n > MAX_FRAME:
            raise ValueError(f"Frame zu groß: {n}")
        key = self._take(4) if masked else None
        payload = self._take(n)
        if key:
            payload = bytes(c ^ key[i % 4] for i, c in enumerate(payload))
        return fin, opcode, masked, payload


def envelope(device_id, op, content, durable=True):
    """Server→Gerät-Umschlag (Feldsatz wie in der Freemial-Protokollbeschreibung)."""
    now_ms = int(time.time() * 1000)
    return {
        "messageId": None, "receiverId": f"device://{device_id}", "senderId": "broker://device",
        "clientId": None, "mime": "application/json", "creationDate": now_ms, "dispatchDate": None,
        "changeDate": None, "timeout": 1800000, "useCaseId": None, "redelivered": 0, "durable": durable,
        "async": False, "messageStatus": "Pending", "destinationTopic": None, "scheduledDelay": 0,
        "content": content, "softwareVersion": None, "op": op,
    }


def binding_status(device_id, code):
    now_ms = int(time.time() * 1000)
    return envelope(device_id, "bindingStatus", {
        "bindingId": 6805, "deviceId": device_id, "userId": None, "state": "BOUND",
        "changeDate": now_ms, "code": code, "name": None, "user": None,
    })


def control_server(host, port, log):
    """Lokaler Steuer-Port: pro Verbindung eine JSON-Zeile {"op": ..., "content": ..., "durable": bool}.

    Sendet die Nachricht im Umschlag an das zuletzt verbundene Gerät. Antwortet mit einer JSON-Zeile.
    """
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(4)
    while True:
        c, _ = srv.accept()
        try:
            c.settimeout(5)
            buf = b""
            while not buf.endswith(b"\n") and len(buf) < 65536:
                chunk = c.recv(4096)
                if not chunk:
                    break
                buf += chunk
            req = json.loads(buf.decode("utf-8"))
            with _devices_lock:
                if not _devices:
                    raise RuntimeError("kein Gerät verbunden (evtl. Standby zwischen zwei Polls)")
                conn_id = max(_devices)
                dev = _devices[conn_id]
            msg = envelope(dev["device_id"], req["op"], req.get("content"), req.get("durable", True))
            log.write(conn_id, dev["peer"], "meta", "control_send", req["op"])
            dev["send"](0x1, json.dumps(msg).encode(), "json", msg)
            answer = {"ok": True, "conn": conn_id, "since": dev["since"]}
        except Exception as e:
            answer = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        try:
            c.sendall((json.dumps(answer) + "\n").encode())
            c.close()
        except OSError:
            pass


def handle(sock, addr, log, args):
    conn = next(_conn_ids)
    peer = f"{addr[0]}:{addr[1]}"
    send_lock = threading.Lock()
    alive = threading.Event()
    alive.set()

    def send(opcode, payload, kind, data=None):
        with send_lock:
            sock.sendall(build_frame(opcode, payload))
        log.write(conn, peer, "out", kind, data)

    log.write(conn, peer, "meta", "tcp_connect")
    try:
        sock.settimeout(30)
        request_line, headers, rest = read_http_request(sock)
        if "deviceId=" in request_line:
            serial = request_line.split("deviceId=", 1)[1].split()[0].split("&")[0]
            if serial:
                _secrets.add(serial)
        log.write(conn, peer, "in", "http_request", request_line, headers=headers)
        hmap = {k.lower(): v for k, v in headers}
        key = hmap.get("sec-websocket-key")
        if not key or "websocket" not in hmap.get("upgrade", "").lower():
            body = b"openTemial lauscher\n"
            sock.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Type: text/plain\r\nContent-Length: "
                         + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
            log.write(conn, peer, "out", "http_404")
            return
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        # Header-Schreibweise bewusst exakt (das Gerät liest Header laut Freemial case-sensitiv).
        resp = ("HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n\r\n")
        sock.sendall(resp.encode())
        log.write(conn, peer, "out", "http_101", resp.split("\r\n")[:4])
        sock.settimeout(None)
        serial_now = request_line.split("deviceId=", 1)[1].split()[0].split("&")[0] if "deviceId=" in request_line else ""
        with _devices_lock:
            _devices[conn] = {"send": send, "device_id": serial_now, "peer": peer, "since": jetzt()}

        if args.ping > 0:
            def pinger():
                while alive.wait(0) and not _sleep_or_stop(alive, args.ping):
                    try:
                        send(0x9, b"openTemial", "ping")
                    except OSError:
                        return
            threading.Thread(target=pinger, daemon=True).start()

        reader = FrameReader(sock, rest)
        fragments, frag_op = [], None
        while True:
            fin, opcode, masked, payload = reader.next()
            if opcode == 0x0:
                fragments.append(payload)
                if not fin:
                    continue
                opcode, payload, fragments = frag_op, b"".join(fragments), []
            elif opcode in (0x1, 0x2) and not fin:
                frag_op, fragments = opcode, [payload]
                continue

            if opcode == 0x1:
                text = payload.decode("utf-8", errors="replace")
                try:
                    msg = json.loads(text)
                except ValueError:
                    log.write(conn, peer, "in", "text", text, masked=masked)
                    continue
                op = msg.get("op") if isinstance(msg, dict) else None
                if op == "bind":
                    # bind.code ist der Pairing-Code aus dem QR, also vor dem Loggen maskieren.
                    sender = str(msg.get("senderId", ""))
                    device_id = sender.split("://", 1)[1] if "://" in sender else sender
                    code = (msg.get("content") or {}).get("code")
                    for s in (device_id, code):
                        if isinstance(s, str) and len(s) >= 6:
                            _secrets.add(s)
                log.write(conn, peer, "in", "json", msg, masked=masked)
                if op == "bind" and args.answer_bind:
                    reply = binding_status(device_id, code)
                    send(0x1, json.dumps(reply).encode(), "json", reply)
            elif opcode == 0x2:
                log.write(conn, peer, "in", "binary", payload[:4096].hex(), length=len(payload))
            elif opcode == 0x8:
                code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else None
                log.write(conn, peer, "in", "close", payload[2:].decode("utf-8", "replace"), code=code)
                try:
                    send(0x8, payload[:2], "close")
                except OSError:
                    pass
                return
            elif opcode == 0x9:
                log.write(conn, peer, "in", "ping", payload.hex())
                send(0xA, payload, "pong")
            elif opcode == 0xA:
                log.write(conn, peer, "in", "pong", payload.hex())
            else:
                log.write(conn, peer, "in", "unknown_opcode", payload[:256].hex(), opcode=opcode)
    except Exception as e:  # nie abstürzen, nur protokollieren
        log.write(conn, peer, "meta", "error", f"{type(e).__name__}: {e}")
    finally:
        with _devices_lock:
            _devices.pop(conn, None)
        alive.clear()
        try:
            sock.close()
        except OSError:
            pass
        log.write(conn, peer, "meta", "tcp_close")


def _sleep_or_stop(event, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if not event.is_set():
            return True
        time.sleep(0.5)
    return not event.is_set()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--log-dir", default="captures")
    p.add_argument("--ping", type=float, default=30, help="Ping-Intervall in s, 0 = aus")
    p.add_argument("--no-bind-answer", dest="answer_bind", action="store_false",
                   help="bind nicht beantworten (nur mitschreiben)")
    p.add_argument("--no-mask", dest="mask", action="store_false",
                   help="Seriennummer in der Konsolenausgabe nicht maskieren")
    p.add_argument("--control-port", type=int, default=8766,
                   help="lokaler Steuer-Port (nur 127.0.0.1) für senden.py, 0 = aus")
    args = p.parse_args()

    log = Log(args.log_dir, args.mask)
    if args.control_port:
        threading.Thread(target=control_server, args=("127.0.0.1", args.control_port, log), daemon=True).start()
        print(f"Steuer-Port 127.0.0.1:{args.control_port}", flush=True)
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.host, args.port))
    srv.listen(16)
    print(f"Lauscher auf {args.host}:{args.port}, Log: {log.path}", flush=True)
    try:
        while True:
            s, a = srv.accept()
            threading.Thread(target=handle, args=(s, a, log, args), daemon=True).start()
    except KeyboardInterrupt:
        print("beendet", file=sys.stderr)


if __name__ == "__main__":
    main()
