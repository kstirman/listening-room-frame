"""Optional stereo playback strip. Track hints are display-only on a trusted LAN."""
import hashlib
import re
import socket
import time
from urllib.parse import urlsplit

from PIL import ImageDraw

import upnp_observer


def resource(position, uri):
    root = upnp_observer._root(position.get('TrackMetaData'))
    if root is None:
        return
    for res in root.iter():
        if res.tag.split('}')[-1] == 'res' and res.text == uri:
            if res.get('nrAudioChannels', '2') != '2':
                return
            hz, bits = res.get('sampleFrequency', ''), res.get('bitsPerSample', '')
            if re.fullmatch('[0-9]{4,6}', hz) and bits in ('16', '24', '32'):
                return int(hz), int(bits)


class Signal:
    def __init__(self, config):
        self.config = config
        self.last = self.key = self.audio = None
        self.sock = None
        self.reset()
        if config.get('receiver'):
            local, peer, port = config['receiver']
            with_socket = None
            try:
                with_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                with_socket.bind((local, port))
                with_socket.connect((peer, port))
                with_socket.setblocking(False)
                self.sock = with_socket
            except OSError:
                if with_socket is not None:
                    with_socket.close()

    def reset(self):
        self.key = self.last = self.audio = None
        self.expires = 0

    def receive(self):
        if self.sock is None:
            return
        for _ in range(32):
            try:
                data = self.sock.recv(128)
            except OSError:
                break
            match = re.fullmatch(rb'(\d{10}\.\d{1,9}) ([0-9a-f]{24}) (\d{4,6}) (16|24|32) ([01])', data)
            if match and abs(time.time() - float(match[1])) < 30:
                self.expires = time.monotonic() + 7200
                self.last = (match[2].decode(), int(match[3]), int(match[4]), match[5] == b'1')

    def read(self, position, uri):
        self.receive()
        if not uri:
            return
        key = hashlib.sha256(uri.encode()).digest()
        if self.key != key:
            self.key = key
            self.audio = resource(position, uri)
        url = urlsplit(uri)
        hints = re.fullmatch(r'/audio/j([fn])([ql])-[a-f0-9-]{36}\.wav', url.path)
        mode = self.config.get('bridges', {}).get(url.netloc)
        tagged = hints and mode == {'f': 'fir', 'n': 'flat'}[hints[1]]
        direct = url.netloc in self.config.get('direct', [])
        host = url.hostname or ''
        qobuz = (host in ('streaming-qobuz-std.akamaized.net', 'streaming-qobuz-sec.akamaized.net')
                 or host.endswith('.qbz.audio')
                 or (host.startswith('streaming') and host.endswith('.qobuz.com')))
        if not (tagged or direct or qobuz):
            return
        live = (self.last and time.monotonic() < self.expires
                and self.last[0] == hashlib.sha256(uri[:80].encode()).hexdigest()[:24])
        fmt = self.last[1:3] if live else self.audio
        if not fmt:
            return
        rate, bits = fmt
        if not 8000 <= rate <= 768000:
            return
        return {'player': 'JPLAY' if tagged else '',
                'source': ('Qobuz' if hints[2] == 'q' else 'Local') if tagged else ('Qobuz' if qobuz else 'Local'),
                'mode': mode if tagged else ('bypass' if live else ''),
                'rate': rate, 'bits': bits, 'diretta': bool(live),
                'dds': bool(live and self.last[3])}


def draw(canvas, info, font):
    if not info:
        return
    rate, bits = info['rate'], info['bits']
    labels = [info['player'], info['source'], f'{bits} bit', f'{rate/1000:g} kHz',
              f'{round(rate*bits*2/1000):,} kbps PCM']
    line = '  ·  '.join(filter(None, labels))
    pen = ImageDraw.Draw(canvas, 'RGBA')
    face = font(46)
    right = canvas.width - 104
    top = canvas.height - 196
    width = int(pen.textlength(line, font=face))
    left = right - max(width, 950) - 64
    pen.rounded_rectangle((left, top, right, top+151), radius=24, fill=(10, 15, 19, 205))
    pen.text((right-32, top+43), line, font=face, anchor='rm', fill='#f8f6ef')
    x = right-32
    for key, label, color in [('fir', 'Correction', '#80e6a4'), ('flat', 'Flat', '#a0d8ff'),
                              ('bypass', 'Bypass', '#d6afff')]:
        if info['mode'] == key:
            pen.text((x, top+109), label, font=face, anchor='rm', fill=color)
            x -= int(pen.textlength(label, font=face)) + 30
            pen.ellipse((x-11, top+98, x+11, top+120), fill=color)
            x -= 44
    for badge in ('DPDK', 'DDS', 'Diretta'):
        if info.get(badge.lower()):
            face = font(35)
            w = int(pen.textlength(badge.upper(), font=face)) + 36
            pen.rounded_rectangle((x-w, top+81, x, top+136), radius=9, outline='#dfdcd3', width=2)
            pen.text((x-w/2, top+109), badge.upper(), font=face, anchor='mm', fill='#f8f6ef')
            x -= w+18
