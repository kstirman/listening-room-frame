"""Check only the local vendor endpoints. Do not follow redirects."""
from http.client import HTTPConnection
import os
import time
from xml.etree import ElementTree


def local(port, path):
    client = HTTPConnection("localhost", port, timeout=2)
    try:
        client.request("GET", path)
        response = client.getresponse()
        body = response.read(262145)
        if response.status != 200 or len(body) > 262144:
            raise ValueError("Invalid local response")
        return body
    finally:
        client.close()


def ready(name):
    if local(8996, "/ping").strip() != b"Pong":
        return False
    description = ElementTree.fromstring(local(8998, "/device_streamer.xml"))
    return (bool(name) and description.findtext(".//{*}friendlyName") == name
            and any(":AVTransport:" in (item.text or "")
                    for item in description.findall(".//{*}serviceType")))


if __name__ == "__main__":
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if ready(os.environ["STREAMER_NAME"]):
                break
        except (OSError, ValueError, ElementTree.ParseError):
            pass
        time.sleep(2)
    else:
        raise SystemExit("ConvoStreamer did not become ready")
