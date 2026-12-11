"""Host negative controls and a real loopback run; never touches ZX hardware."""
import asyncio
import contextlib
import io
from pathlib import Path
import tempfile
import time
import unittest

from irc_lab import parse_line
from rtc_single_run import PREFIX, RtcLab, assess, checksum


class ReportTest(unittest.TestCase):
    def fixture(self):
        expected, samples = {}, []
        for i, tod in enumerate((86399, 0, 1)):
            token = f'Q{i:06d}'
            expected[token] = dict(sent_s=i, stream=[i, 17, 18])
            h, rest = divmod(tod, 3600)
            m, s = divmod(rest, 60)
            samples.append(dict(token=token, received_s=i + .02, valid=1,
                                hour=h, minute=m, second=s, quantum=1,
                                wall_hour=h, wall_minute=m, lines=i, sum1=17,
                                sum2=18, uart_faults=0, calls=i + 1))
        return expected, samples

    def test_midnight_and_upper_bound(self):
        expected, samples = self.fixture()
        result = assess(samples, expected, True)
        self.assertEqual(result['status'], 'pass', result)
        self.assertEqual(result['rtc_call_upper_bound_ms_max'], 20)

    def test_bad_evidence_cannot_pass(self):
        for field, value in (('sum1', 0), ('lines', 9), ('uart_faults', 1),
                             ('valid', 0), ('wall_minute', 7), ('calls', 99),
                             ('quantum', 0), ('second', 60)):
            expected, samples = self.fixture()
            samples[1][field] = value
            self.assertEqual(assess(samples, expected, True)['status'], 'fail', field)
        expected, samples = self.fixture()
        self.assertEqual(assess(samples[:-1], expected, True)['status'], 'fail')
        self.assertEqual(assess(samples, expected, False)['status'], 'incomplete')

    def test_drift_and_checksum_order(self):
        expected, samples = self.fixture()
        samples[2]['second'] = 20
        self.assertEqual(assess(samples, expected, True)['status'], 'fail')
        self.assertNotEqual(checksum((0, 0), 'ab'), checksum((0, 0), 'ba'))
        self.assertNotEqual(checksum((0, 0), 'ab'), checksum((0, 0), 'a'))

    def test_reception_requires_integrity_and_no_rtc(self):
        expected = {'E000001': dict(sent_s=1, stream=[5, 17, 18])}
        sample = dict(token='E000001', received_s=1.1, lines=5, sum1=17,
                      sum2=18, uart_faults=0, calls=0)
        self.assertEqual(assess([sample], expected, True, True)['status'], 'pass')
        for field, value in (('sum1', 0), ('lines', 4), ('uart_faults', 1), ('calls', 1)):
            self.assertEqual(assess([dict(sample, **{field: value})], expected, True, True)['status'], 'fail')
        self.assertEqual(assess([], {}, True, True)['status'], 'fail')
        self.assertEqual(assess([], expected, True, True)['status'], 'fail')
        expected, samples = self.fixture()
        self.assertEqual(assess(samples, expected, True, True)['status'], 'fail')


class LoopbackTest(unittest.IsolatedAsyncioTestCase):
    async def test_single_automatic_run(self):
        await self.run_client(False)

    async def test_reception_only_run(self):
        await self.run_client(True)

    async def run_client(self, reception_only):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            lab = RtcLab(directory, duration=2.2, baseline=0, rate=4000, reception_only=reception_only)
            server = await asyncio.start_server(lab.accept, '127.0.0.1', 0, limit=512)
            reader, writer = await asyncio.open_connection('127.0.0.1', server.sockets[0].getsockname()[1])
            sums, count, calls = (0, 0), 0, 0
            origin = time.monotonic()

            async def client():
                nonlocal sums, count, calls
                while raw := await reader.readline():
                    line = raw.decode('ascii').rstrip('\r\n')
                    command, args = parse_line(line)
                    if command == '376':
                        writer.write(b'JOIN #rtctest\r\n')
                    if line.startswith(PREFIX):
                        sums = checksum(sums, line)
                        count += 1
                    if command == 'PING':
                        token = args[-1].split()[-1]
                        valid = int(token.startswith('Q'))
                        calls += valid
                        second = int(time.monotonic() - origin) % 60
                        numbers = [valid, 12, 34, second, 1, 12, 34, count, *sums, 0, calls]
                        writer.write(('NOTICE rtclab :RD1 ' + token + ' ' +
                                      ' '.join(map(str, numbers)) + '\r\n').encode())
                        writer.write(('PONG :RD1 ' + token + '\r\n').encode())
                    await writer.drain()

            task = asyncio.create_task(client())
            writer.write(b'NICK RTCTest\r\nUSER test 0 * :test\r\n')
            await writer.drain()
            try:
                await asyncio.wait_for(lab.stopping.wait(), 6)
                self.assertEqual(lab.run['status'], 'pass', lab.run)
                self.assertGreater(lab.run['chat_lines'], 20)
                if reception_only:
                    self.assertEqual(lab.run['rtc_samples'], 0)
                    self.assertEqual(calls, 0)
                else:
                    self.assertGreaterEqual(lab.run['rtc_samples'], 2)
                self.assertEqual(len(list(Path(directory).glob('rtc-*.json'))), 1)
                self.assertTrue(lab.attempted)
            finally:
                writer.close()
                await writer.wait_closed()
                # Closing our own writer can reset a drain still pending in client() (macOS).
                with contextlib.suppress(ConnectionResetError):
                    await task
                server.close()
                await server.wait_closed()


if __name__ == '__main__':
    unittest.main()
