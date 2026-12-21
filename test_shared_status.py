import io
import unittest
from unittest.mock import MagicMock, Mock, patch
from bridge import Bridge, SERVICE


@patch.dict('os.environ', DSP_STATUS_SOCKET='/unused')
class SharedStatus(unittest.TestCase):
    def setUp(self):
        self.b = Bridge.__new__(Bridge)
        self.b.config = {'renderer': 'http://192.0.2.1:1234'}
        self.b.session = Mock()

    @patch('bridge.socket.socket')
    def test_valid_raw_status(self, sock):
        client = sock.return_value.__enter__.return_value
        client.makefile.return_value = io.BytesIO((
            f'<Envelope><Body><u:GetTransportInfoResponse xmlns:u="{SERVICE}">'
            '<CurrentTransportState>PLAYING</CurrentTransportState>'
            '</u:GetTransportInfoResponse></Body></Envelope>').encode())
        self.assertEqual(self.b.soap('GetTransportInfo')['CurrentTransportState'], 'PLAYING')
        client.sendall.assert_called_once_with(b'192.0.2.1:1234 GetTransportInfo\n')
        self.b.session.post.assert_not_called()

    @patch('bridge.socket.socket')
    def test_invalid_response_falls_back(self, sock):
        self.b.session.post.return_value.content = b'<Envelope><State>STOPPED</State></Envelope>'
        sock.return_value.__enter__.return_value.makefile.return_value = io.BytesIO(b'<bad>')
        self.assertEqual(self.b.soap('GetPositionInfo')['State'], 'STOPPED')
        self.b.session.post.assert_called_once()

    def test_custom_url_and_writes_bypass(self):
        self.assertIsNone(self.b._shared_status('Stop'))
        self.b.config['renderer_control_url'] = 'http://192.0.2.1/custom'
        self.assertIsNone(self.b._shared_status('GetPositionInfo'))
