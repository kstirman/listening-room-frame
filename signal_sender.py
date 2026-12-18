"""Forward format changes from a Diretta renderer journal, never media URLs."""
import hashlib
import re
import socket
import subprocess
import sys
import time


class Renderer:
    def __init__(self):
        self.mode = self.uri = self.pending = self.fmt = None
        self.online = False

    def event(self, line):
        if 'Release()' in line or 'Stopped diretta' in line:
            self.__init__()
        elif 'Current URI set' in line or 'Opening track (new' in line:
            self.uri = self.pending = self.fmt = None
            self.online = False
        elif '[AudioDecoder] Opening: ' in line:
            value = line.split('[AudioDecoder] Opening: ', 1)[1].removesuffix('...')
            self.pending = hashlib.sha256(value.encode()).hexdigest()[:24]
        elif 'Transitioning to next track (gapless)' in line or '[AudioEngine] Track opened:' in line:
            self.uri, self.pending = self.pending, None
            self.fmt = None
        elif 'SDK profile after connectWait:' in line:
            self.mode = bool(re.search(r'\bmsMode=4\b', line))
        elif '[DirettaSync]' in line and 'OPEN COMPLETE' in line:
            self.online = True
        elif '[AudioDecoder] PCM BYPASS enabled' in line:
            match = re.search(r'/(\d+)Hz/(\d+)bit', line)
            if match:
                self.fmt = match.groups()
        else:
            return
        if self.online and self.uri and self.fmt and (
                'OPEN COMPLETE' in line or 'PCM BYPASS enabled' in line):
            return ' '.join((self.uri, *self.fmt, str(int(bool(self.mode)))))


def main(local, remote, port):
    state = Renderer()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((local, int(port)))
        with subprocess.Popen(['journalctl', '-b', '-u', 'diretta-renderer', '-n', '1000',
                               '-f', '--no-pager', '-o', 'short-unix'],
                              stdout=subprocess.PIPE, text=True, errors='replace') as proc:
            for line in proc.stdout:
                stamp, _, content = line.rstrip().partition(' ')
                if not re.fullmatch(r'\d+\.\d+', stamp):
                    continue
                result = state.event(content)
                if result and abs(time.time() - float(stamp)) < 15:
                    try:
                        sock.sendto(f'{stamp} {result}'.encode(), (remote, int(port)))
                    except OSError:
                        pass
    raise SystemExit(1)


if __name__ == '__main__':
    main(*sys.argv[1:])
