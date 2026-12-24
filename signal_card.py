"""Optional stereo playback strip. Track hints are display-only on a trusted LAN."""
import hashlib
import re
import socket
import time
from urllib.parse import urlsplit

from PIL import ImageDraw

import upnp_observer


DSP_MODES = {'u': 'unity', 'f': 'fir', 'n': 'flat'}
DSP_AUDIO = re.compile(r'/audio/(?:(j[ufn][ql]|a[ufn][xlq])-)?[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.wav')


def resource(position, uri, *, native_depth=False):
    root = upnp_observer._root(position.get('TrackMetaData'))
    if root is None:
        return
    for res in root.iter():
        if res.tag.split('}')[-1] == 'res' and res.text == uri:
            if res.get('nrAudioChannels', '2') != '2':
                return
            hz, bits = res.get('sampleFrequency', ''), res.get('bitsPerSample', '')
            if re.fullmatch('[0-9]{4,6}', hz):
                if bits in ('16', '24', '32'):
                    return int(hz), int(bits)
                if native_depth and 'bitsPerSample' not in res.attrib:
                    # Unity can learn the delivery depth after queue submission.
                    return int(hz), None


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
        url = urlsplit(uri)
        hints = re.fullmatch(r'/audio/j([fn])([ql])-[a-f0-9-]{36}\.wav', url.path)
        mode = self.config.get('bridges', {}).get(url.netloc)
        key = hashlib.sha256(uri.encode()).digest()
        if self.key != key:
            self.key = key
            self.audio = resource(position, uri, native_depth=mode == 'unity')
        tagged = hints and mode == {'f': 'fir', 'n': 'flat'}[hints[1]]
        # Keep legacy unmarked Unity streams recognizable without guessing the player.
        unity = False
        if mode == 'unity' and url.scheme == 'http' and not url.query and not url.fragment:
            hints = re.fullmatch(r'/audio/(?:j(u)([ql])-)?[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.wav',
                                 url.path)
            unity = hints is not None
            tagged = unity and hints[1] == 'u'
        link = DSP_AUDIO.fullmatch(url.path)
        marker = link and link[1]
        studio = (marker and marker.startswith('a') and DSP_MODES[marker[1]] == mode
                  and uri == f'http://{url.netloc}{url.path}' and url.username is None)
        media = url.scheme in ('http', 'https') and url.username is None and bool(url.path.strip('/'))
        proxy = media and mode == 'convoproxy'
        direct = media and mode is None and url.netloc in self.config.get('direct', [])
        host = url.hostname or ''
        qobuz = (host in ('streaming-qobuz-std.akamaized.net', 'streaming-qobuz-sec.akamaized.net')
                 or host.endswith('.qbz.audio')
                 or (host.startswith('streaming') and host.endswith('.qobuz.com')))
        qobuz = media and mode is None and qobuz
        if not (studio or tagged or unity or proxy or direct or qobuz):
            return
        live = (self.last and time.monotonic() < self.expires
                and self.last[0] == hashlib.sha256(uri[:80].encode()).hexdigest()[:24])
        fmt = self.last[1:3] if live else self.audio
        # A known media endpoint identifies the route even without format metadata.
        if not fmt or not 8000 <= fmt[0] <= 768000:
            if not (studio or direct or qobuz or proxy):
                return
            fmt = (None, None)
        rate, bits = fmt
        if studio:
            # An opaque Audirvāna stream can carry either local or remote audio.
            source = {'x': '', 'l': 'Local Server', 'q': 'Qobuz'}[marker[2]]
        elif tagged:
            source = 'Qobuz' if hints[2] == 'q' else 'Local Server'
        elif unity or proxy:
            source = 'DSPBridge'
        else:
            source = 'Qobuz' if qobuz else 'Local Server'
            mode = 'bypass' if live else 'direct'
        return {'player': 'Audirvāna' if studio else 'JPLAY' if tagged else '',
                'source': source,
                'mode': mode,
                'rate': rate, 'bits': bits, 'diretta': bool(live),
                'dds': bool(live and self.last[3])}


def draw(canvas, info, font, *, left=2250):
    """Two quiet rows aligned to the music column on a 4K card."""
    if not info:
        return
    pen = ImageDraw.Draw(canvas, 'RGBA')
    right, top = canvas.width - 100, canvas.height - 196
    pen.line((left, top, right, top), fill=(226, 218, 201, 86), width=2)
    primary = (242, 242, 244)
    muted = (201, 202, 206)
    route = '   ·   '.join(filter(None, (info['source'], info['player'])))
    rate, bits = info['rate'], info['bits']
    badges = '   '.join(k for k in ('DIRETTA', 'DDS', 'DPDK') if info.get(k.lower()))
    face = font(56)
    pen.text((left, top+60), route, font=face, anchor='lm', fill=primary)
    mode = {'unity': ('Unity', '#a0d8ff'), 'fir': ('Correction', '#80e6a4'), 'flat': ('Flat', '#a0d8ff'),
            'convoproxy': ('ConvoProxy', '#ffae63'), 'direct': ('Direct', '#d6afff'),
            'bypass': ('Bypass', '#d6afff')}.get(info['mode'])
    if mode:
        label, color = mode
        x = right - round(pen.textlength(label, font=face)) - 32
        pen.ellipse((x-10, top+50, x+10, top+70), fill=color)
        pen.text((right, top+60), label, font=face, anchor='rm', fill=color)
    if rate and bits:
        audio = f'{bits} bit   ·   {rate/1000:g} kHz   ·   {round(rate*bits*2/1000):,} kbps PCM'
        space = right-left - (pen.textlength(badges, font=font(40))+45 if badges else 0)
        size = 52
        while size > 34 and pen.textlength(audio, font=font(size)) > space:
            size -= 2
        pen.text((left, top+122), audio, font=font(size), anchor='lm', fill=muted)
    if badges:
        pen.text((right, top+122), badges, font=font(40), anchor='rm', fill=muted)
