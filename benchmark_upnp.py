"""Offline UPnP replay. No renderer, network, credentials or TV required."""
import argparse
from html import escape
import platform
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns
from types import SimpleNamespace
from unittest.mock import patch

from bridge import Bridge
from upnp_observer import python_observe


def response(body):
    xml = '<Envelope><Body><Response>' + body + '</Response></Body></Envelope>'
    return SimpleNamespace(content=xml.encode())


def position(track, credits, elapsed):
    people = ''.join(f'<artist role="Performer">Player {n}</artist>' for n in range(credits))
    didl = (f'<item id="qobuz/track/{track}" parentID="qobuz/album/example">'
            f'<album>Demo</album><title>Movement {track}</title>{people}'
            f'<res duration="0:05:09">https://media.example/{track}</res></item>')
    return response(f'<TrackMetaData>{escape(didl)}</TrackMetaData>'
                    f'<TrackDuration>0:05:09</TrackDuration><RelTime>0:00:{elapsed:02}</RelTime>')


def run(bridge, replies, count, reset):
    transport = response('<CurrentTransportState>PLAYING</CurrentTransportState>')
    index = 0

    def offline(*args, **kwargs):
        nonlocal index
        if 'GetTransportInfo' in kwargs['data']:
            return transport
        index = 1 - index
        return replies[index]

    with patch('bridge.fetch', offline):
        bridge._upnp.clear()
        for _ in range(50):
            bridge.playback()
        times = []
        start = process_time_ns()
        for _ in range(count):
            if reset:
                bridge._upnp.clear()
            before = perf_counter_ns()
            bridge.playback()
            times.append(perf_counter_ns() - before)
        cpu = (process_time_ns() - start) / count
    return cpu / 1000, quantiles(times, n=100)[94] / 1000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--polls', type=int, default=2000)
    parser.add_argument('--rounds', type=int, default=5)
    args = parser.parse_args()
    if args.polls < 100 or args.rounds < 1:
        parser.error('Use at least 100 polls and one round')
    print(platform.system(), platform.machine(), platform.python_version())
    print('Median round, microseconds per poll (includes SOAP parsing, excludes I/O)')
    print('case            engine       CPU   p95 wall')
    with TemporaryDirectory() as root:
        engines = {key: Bridge({'upnp_observer': key, 'renderer': 'http://renderer.example',
                                'local_art_hosts': []}, root + '/' + key)
                   for key in ('python', 'rust')}
        try:
            if engines['rust']._upnp.observe is python_observe:
                raise SystemExit('Build the optional release wheel first')
            for name, credits, changed, reset in [('no reuse', 5, False, True),
                                                   ('same track', 5, False, False),
                                                   ('track change', 5, True, False),
                                                   ('100 credits', 100, True, False)]:
                replies = [position(1, credits, 1), position(2 if changed else 1, credits, 3)]
                samples = {key: [] for key in engines}
                for i in range(args.rounds):
                    for key in (reversed(engines) if i % 2 else engines):
                        samples[key].append(run(engines[key], replies, args.polls, reset))
                for key, pairs in samples.items():
                    cpu, latency = map(median, zip(*pairs))
                    print(f'{name:15} {key:8} {cpu:8.2f} {latency:10.2f}', flush=True)
        finally:
            for b in engines.values():
                b.session.close()


if __name__ == '__main__':
    main()
