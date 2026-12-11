"""Loopback integration tests for the IRC laboratory, including negative controls."""
import asyncio
import contextlib
import io
import json
from pathlib import Path
import socket
import tempfile
from types import SimpleNamespace
import unittest

from irc_lab import Lab, SCENARIOS, options, parse_line, payload, query, request, wire


class LabTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='irc-lab-')
        self.lab = Lab(self.temp.name)
        self.server = await asyncio.start_server(self.lab.accept, '127.0.0.1', 0, limit=512)
        self.control = await asyncio.start_server(self.lab.control, '127.0.0.1', 0, limit=4096)
        self.writer = None
        self.reader_task = None
        self.mode = 'good'
        self.lines = []
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__()

    async def asyncTearDown(self):
        await self.lab.command({'action': 'stop'})
        if self.writer:
            self.writer.close()
            await self.writer.wait_closed()
        if self.reader_task:
            await self.reader_task
        for server in (self.server, self.control):
            server.close()
            await server.wait_closed()
        await asyncio.sleep(0.02)
        self.output.__exit__(None, None, None)
        self.temp.cleanup()

    async def control_request(self, request):
        reader, writer = await asyncio.open_connection('127.0.0.1', self.control.sockets[0].getsockname()[1])
        writer.write(json.dumps(request).encode() + b'\n')
        await writer.drain()
        response = json.loads(await asyncio.wait_for(reader.readline(), 2))
        writer.close()
        await writer.wait_closed()
        return response

    async def connect(self, fragmented=False):
        reader, self.writer = await asyncio.open_connection('127.0.0.1', self.server.sockets[0].getsockname()[1])

        async def client():
            while raw := await reader.readline():
                line = raw.decode('ascii').rstrip('\r\n')
                self.lines.append(line)
                command, args = parse_line(line)
                if command == '376':
                    self.writer.write(b'JOIN #test\r\n')
                if command == 'PING':
                    if self.mode == 'disconnect':
                        self.writer.close()
                        return
                    if self.mode == 'drop':
                        continue
                    token = args[-1] + ('broken' if self.mode == 'corrupt' else '')
                    answer = f'PONG lab.test :{token}\r\n'.encode()
                    self.writer.write(answer * (2 if self.mode == 'duplicate' else 1))
                    if self.mode == 'unasked':
                        self.writer.write(b'PONG lab.test\r\n')
                    await self.writer.drain()

        self.reader_task = asyncio.create_task(client())
        registration = b'PASS do-not-log\r\nUSER zx 0 * :test\r\nNICK act\r\n'
        for offset in range(0, len(registration), 1 if fragmented else len(registration)):
            self.writer.write(registration[offset:offset + (1 if fragmented else len(registration))])
            await self.writer.drain()
            await asyncio.sleep(0)
        await self.wait_for(lambda: self.lab.client and '#test' in self.lab.client['channels'])

    async def wait_for(self, predicate):
        async with asyncio.timeout(3):
            while not predicate():
                await asyncio.sleep(0.01)

    async def run_case(self, scenario='burst', **kw):
        response = await self.control_request(dict(action='run', scenario=scenario, count=8,
                                                  rate=0, settle=0.05, **kw))
        self.assertTrue(response['ok'], response)
        await self.wait_for(lambda: self.lab.task.done())
        report = self.lab.run
        self.assertEqual(json.loads(Path(report['report_path']).read_text()), report)
        self.assertNotIn('do-not-log', json.dumps(report))
        return report

    async def test_all_scenarios_fragmentation_and_reuse(self):
        await self.connect(fragmented=True)
        for scenario in SCENARIOS:
            report = await self.run_case(scenario, fragment=7)
            self.assertEqual(report['status'], 'pass', report)
            self.assertEqual(report['pings_sent'], report['pongs'])
            self.assertEqual(report['unanswered_tokens'], [])
            self.assertTrue(report['sending_complete'])
            self.assertGreater(report['bytes_accepted'], 0)
        self.assertTrue(any('\x01ACTION waves to act\x01' in line for line in self.lines))
        self.assertTrue(any(' NOTICE #test :act' in line for line in self.lines))

    async def test_unasked_client_pong_is_not_a_reply(self):
        await self.connect()
        self.mode = 'unasked'
        report = await self.run_case()
        self.assertEqual((report['status'], report['unexpected_pongs']), ('pass', 0))

    async def test_missing_corrupt_and_duplicate_pongs_fail(self):
        await self.connect()
        for mode in ('drop', 'corrupt', 'duplicate'):
            self.mode = mode
            report = await self.run_case()
            self.assertEqual(report['status'], 'fail', mode)
            if mode == 'duplicate':
                self.assertGreater(report['duplicates'], 0)
            else:
                self.assertTrue(report['unanswered_tokens'])
            if mode == 'corrupt':
                self.assertGreater(report['unexpected_pongs'], 0)

    async def test_stop_overlap_deadline_and_disconnect_are_incomplete(self):
        await self.connect()
        response = await self.control_request(dict(action='run', count=100, rate=1))
        self.assertTrue(response['ok'])
        self.assertFalse((await self.control_request(dict(action='run')))['ok'])
        await self.control_request(dict(action='stop'))
        self.assertEqual(self.lab.run['status'], 'incomplete')
        response = await self.control_request(dict(action='run', count=100, rate=1, timeout=0.1))
        self.assertTrue(response['ok'])
        await self.wait_for(lambda: self.lab.task.done())
        self.assertEqual(self.lab.run['reason'], 'TimeoutError')
        self.mode = 'disconnect'
        report = await self.run_case()
        self.assertEqual(report['status'], 'incomplete')
        self.assertFalse((await self.control_request(dict(action='run')))['ok'])

    async def test_control_validation_and_client_keepalive(self):
        self.assertFalse((await self.control_request(dict(action='run')))['ok'])
        for request in ([], {}, {'action': 'run', 'count': 0}, {'action': 'run', 'rate': -1},
                        {'action': 'run', 'settle': float('nan')}, {'action': 'run', 'channel': '#a\r\nQUIT'},
                        {'action': 'run', 'fragment': 513}, {'action': 'run', 'bogus': 1}):
            self.assertFalse((await self.control_request(request))['ok'], request)
        await self.connect()
        self.writer.write(b'PING :client-ping\r\n')
        await self.wait_for(lambda: any('PONG lab.test :client-ping' in line for line in self.lines))
        self.assertFalse((await self.control_request(dict(action='run', channel='#absent')))['ok'])
        self.assertTrue((await self.control_request(dict(action='shutdown')))['ok'])
        self.assertTrue(self.lab.stopping.is_set())

    async def test_startup_motd_registration_then_join(self):
        self.lab.startup_count = 15
        await self.connect()
        await self.wait_for(lambda: self.lab.task.done())
        self.assertEqual(self.lab.run['status'], 'pass')
        self.assertEqual(sum(' 372 ' in line for line in self.lines), 15)
        self.assertLess(next(i for i, line in enumerate(self.lines) if ' 375 ' in line),
                        next(i for i, line in enumerate(self.lines) if ' 376 ' in line))

    async def test_wait_exit_codes(self):
        args = SimpleNamespace(action='wait', control_port=self.control.sockets[0].getsockname()[1], timeout=3)
        self.assertEqual(await request(args), 2)
        await self.connect()
        for mode, expected in (('good', 0), ('drop', 1)):
            self.mode = mode
            await self.run_case()
            self.assertEqual(await request(args), expected)
        await self.control_request(dict(action='run', count=100, rate=1))
        await self.control_request(dict(action='stop'))
        self.assertEqual(await request(args), 2)

    async def test_nonreading_peer_does_not_block_control(self):
        peer = socket.socket()
        peer.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
        peer.setblocking(False)
        try:
            loop = asyncio.get_running_loop()
            await loop.sock_connect(peer, self.server.sockets[0].getsockname())
            await loop.sock_sendall(peer, b'NICK slow\r\nUSER zx 0 * :test\r\n')
            await self.wait_for(lambda: self.lab.client and self.lab.client['registered'])
            response = await self.control_request(dict(action='run', scenario='private', count=100000,
                                                       pad=350, rate=0, timeout=0.3))
            self.assertTrue(response['ok'])
            self.assertTrue((await self.control_request(dict(action='status')))['running'])
            await self.wait_for(lambda: self.lab.task.done())
            self.assertEqual(self.lab.run['status'], 'incomplete')
            self.assertFalse(self.lab.run['sending_complete'])
        finally:
            peer.close()

    async def test_stop_mid_fragment_closes_stream_before_reuse(self):
        await self.connect()
        self.assertTrue((await self.control_request(dict(action='run', fragment=1)))['ok'])
        await self.control_request(dict(action='stop'))
        self.assertEqual(self.lab.run['status'], 'incomplete')
        await self.wait_for(lambda: self.lab.client is None)
        await self.reader_task
        self.writer.close()
        await self.writer.wait_closed()
        await self.connect()
        self.assertEqual((await self.run_case())['status'], 'pass')

    async def test_large_failed_report_remains_queryable(self):
        self.lab.run = dict(status='fail', unanswered_tokens=['L123456789abc-000000-12345678'] * 100001)
        response = await query(self.control.sockets[0].getsockname()[1], {'action': 'status'})
        self.assertEqual(len(response['run']['unanswered_tokens']), 100001)


class PayloadTest(unittest.TestCase):
    def test_bounds_and_framing(self):
        for scenario in SCENARIOS:
            for index in range(8):
                line = payload(scenario, index, 'n' * 15, '#' + 'c' * 20, 350)
                if line:
                    self.assertLessEqual(len(wire(line)), 512)
        with self.assertRaises(ValueError):
            wire('PING :bad\r\nQUIT')
        with self.assertRaises(ValueError):
            wire('x' * 511)
        self.assertEqual(parse_line('PONG :a'), ('PONG', ['a']))
        self.assertEqual(parse_line(':client PONG lab :a'), ('PONG', ['lab', 'a']))
        self.assertEqual(options({'action': 'run'})['scenario'], 'burst')

    def test_server_window_cycle(self):
        lines = [payload('server', i, 'me', '#test', 0) for i in range(5)]
        self.assertTrue(lines[0].startswith(':lab.test NOTICE me :*** seq=000000'), lines[0])
        self.assertTrue(lines[1].startswith(':NickServ!services@lab NOTICE me :seq=000001'), lines[1])
        self.assertTrue(lines[2].startswith(':lab.test WALLOPS :seq=000002'), lines[2])
        self.assertTrue(lines[3].startswith(':Alice!u@lab PRIVMSG #test :seq=000003'), lines[3])
        self.assertTrue(lines[4].startswith(':lab.test NOTICE me :*** seq=000004'), lines[4])
        self.assertIn('server', SCENARIOS)


if __name__ == '__main__':
    unittest.main()
