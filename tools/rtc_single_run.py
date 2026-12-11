"""One automatic Next RTC/UART run. Start this, then JOIN #rtctest with RTC_DIAG=1."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from irc_lab import Lab, wire


PREFIX = ':rtc!u@lab PRIVMSG #rtctest :'
FIELDS = ('valid', 'hour', 'minute', 'second', 'quantum', 'wall_hour',
          'wall_minute', 'lines', 'sum1', 'sum2', 'uart_faults', 'calls')


def checksum(state, line):
    a, b = state
    for byte in line.encode('ascii') + b'\0':
        a = (a + byte) & 65535
        b = (b + a) & 65535
    return a, b


def assess(samples, expected, complete, reception_only=False):
    """Network round trip bounds the call; never label it isolated RTC latency."""
    errors = []
    if not complete:
        errors.append('run did not finish')
    if len(samples) != len(expected):
        errors.append('missing diagnostic replies')
    if reception_only:
        if not any(t.startswith('E') and r['stream'][0] for t, r in expected.items()):
            errors.append('missing final nonempty stream checkpoint')
        if any(t.startswith('Q') for t in expected):
            errors.append('RTC requested during reception-only test')
    previous_calls = 0
    rtc = []
    for sample in samples:
        token = sample['token']
        request = expected[token]
        if [sample[k] for k in ('lines', 'sum1', 'sum2')] != request['stream']:
            errors.append('stream count/checksum mismatch: ' + token)
        if sample['uart_faults']:
            errors.append('UART fault: ' + token)
        if token[0] == 'Q':
            previous_calls += 1
            if (sample['valid'] != 1 or sample['hour'] >= 24 or
                    sample['minute'] >= 60 or sample['second'] >= 60 or
                    sample['quantum'] not in (1, 2)):
                errors.append('invalid RTC: ' + token)
                continue
            if (sample['hour'], sample['minute']) != (sample['wall_hour'], sample['wall_minute']):
                errors.append('wall clock not updated: ' + token)
            rtc.append(sample)
        if sample['calls'] != previous_calls:
            errors.append('RTC call count mismatch: ' + token)
    # Each acquisition happened after request transmission and before reply.
    # Quantization adds uncertainty on the upper side of the RTC timestamp.
    # A common intersection proves only consistency, not exact UTC accuracy.
    intervals = []
    day = 0
    last = None
    for sample in rtc:
        tod = sample['hour'] * 3600 + sample['minute'] * 60 + sample['second']
        if last is not None and last - tod > 43200:
            day += 86400
        last = tod
        stamp = day + tod
        request = expected[sample['token']]
        intervals.append((stamp - sample['received_s'],
                          stamp + sample['quantum'] - request['sent_s']))
    drift = max(0.0, max((lo for lo, _ in intervals), default=0) -
                min((hi for _, hi in intervals), default=0))
    if drift > 0.1:
        errors.append('RTC/host elapsed-time intervals disagree')
    if not reception_only and len(rtc) < 2:
        errors.append('insufficient RTC samples')
    bounds = [s['received_s'] - expected[s['token']]['sent_s'] for s in rtc]
    return dict(status='pass' if not errors else 'fail' if complete else 'incomplete',
                errors=errors, rtc_samples=len(rtc),
                rtc_call_upper_bound_ms_max=round(max(bounds, default=0) * 1000, 3),
                rtc_call_upper_bound_ms_min=round(min(bounds, default=0) * 1000, 3),
                elapsed_time_inconsistency_s=round(drift, 3),
                timing_scope='Request/reply upper bound including network, queue, firmware, drawing and reply; not isolated call duration',
                integrity_scope='Ordered raw chat lines: count and two 16-bit rolling sums; not cryptographic or pixel/rendering proof',
                accuracy_scope=('RTC not exercised' if reception_only else
                                'RTC elapsed time versus host monotonic clock; initial timezone/absolute RTC error is not calibrated'))


class RtcLab(Lab):
    def __init__(self, output, duration=600, baseline=30, rate=4000, reception_only=False):
        super().__init__(output)
        self.duration, self.baseline, self.rate = duration, baseline, rate
        self.reception_only = reception_only
        self.expected = {}
        self.samples = []
        self.unexpected = []
        self.attempted = False
        self.origin = 0.0
        self.stream = [0, 0, 0]

    def received(self, client, command, args):
        if command == 'JOIN' and '#rtctest' in client['channels'] and not self.attempted:
            self.attempted = True
            self.task = asyncio.create_task(self.execute_once(client))
        if command != 'NOTICE' or len(args) != 2 or args[0] != 'rtclab':
            return
        parts = args[1].split()
        if not parts or parts[0] != 'RD1':
            return
        token = parts[1] if len(parts) > 1 else ''
        if (len(parts) != 14 or token not in self.expected or
                any(s['token'] == token for s in self.samples)):
            self.unexpected.append('malformed, unsolicited or duplicate response: ' + token)
            return
        try:
            values = [int(v) for v in parts[2:]]
            if any(v < 0 or v > 65535 for v in values):
                raise ValueError()
        except ValueError:
            self.unexpected.append('invalid response numbers: ' + token)
            return
        self.samples.append(dict(token=token, received_s=time.monotonic() - self.origin,
                                 **dict(zip(FIELDS, values))))
        print(json.dumps(dict(sample=self.samples[-1], expected_stream=self.expected[token]['stream'])), flush=True)

    async def probe(self, client, kind):
        token = f'{kind}{len(self.expected):06d}'
        self.expected[token] = dict(sent_s=time.monotonic() - self.origin, stream=self.stream.copy())
        await self.send(client, 'PING :RD1 ' + token)
        return token

    async def await_replies(self, seconds):
        async with asyncio.timeout(seconds):
            while len(self.samples) < len(self.expected):
                await asyncio.sleep(0.02)

    async def execute_once(self, client):
        self.origin = time.monotonic()
        self.run = dict(status='running', duplicates=0, unexpected_pongs=0,
                        bytes_accepted=0, lines_sent=0, pongs=0)
        complete = False
        reason = None
        wire_bytes = 0
        started_utc = datetime.now(timezone.utc).isoformat()
        print(json.dumps(dict(started=True, peer=client['peer'], reception_only=self.reception_only,
                              duration_s=self.duration, requested_chat_bytes_s=self.rate)), flush=True)
        try:
            await self.probe(client, 'R')
            await self.await_replies(15)
            start = time.monotonic()
            next_probe = start
            async with asyncio.timeout(self.duration + 45):
                while time.monotonic() - start < self.duration:
                    now = time.monotonic()
                    if now >= next_probe:
                        await self.probe(client, 'B' if self.reception_only or now - start < self.baseline else 'Q')
                        next_probe = now + 1.0
                        if len(self.expected) - len(self.samples) > 15:
                            raise TimeoutError('diagnostic replies more than 15 samples behind')
                    if self.stream[0] >= 65535:
                        raise ValueError('16-bit chat counter capacity reached')
                    line = PREFIX + f'{self.stream[0]:05d} ' + ''.join(
                        chr(33 + ((self.stream[0] + j) % 90)) for j in range(100))
                    self.stream[1:] = checksum(self.stream[1:], line)
                    self.stream[0] += 1
                    await self.send(client, line)
                    wire_bytes += len(wire(line))
                    # Never catch up with a burst after a stalled socket write.
                    await asyncio.sleep(len(wire(line)) / self.rate)
                await self.probe(client, 'E')
                await self.await_replies(30)
                complete = True
        except (OSError, ValueError, asyncio.TimeoutError, asyncio.CancelledError) as exc:
            reason = str(exc) or type(exc).__name__
        finally:
            report = assess(self.samples, self.expected, complete, self.reception_only)
            if self.unexpected:
                report['errors'].extend(self.unexpected)
                report['status'] = 'fail' if complete else 'incomplete'
            report.update(started_utc=started_utc, duration_s=self.duration,
                          peer=client['peer'], reception_only=self.reception_only,
                          baseline_s=self.baseline, requested_chat_bytes_s=self.rate,
                          chat_wire_bytes=wire_bytes, chat_lines=self.stream[0],
                          elapsed_s=round(time.monotonic() - self.origin, 3),
                          reason=reason, samples=self.samples, requests=self.expected,
                          hardware_status='Operator-run hardware evidence only when this client is the physical Next',
                          promotion='No automatic release approval; review timing and sustained-throughput evidence')
            path = self.output / ('rtc-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '.json')
            path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
            self.run = report
            print(json.dumps(dict(status=report['status'], report=str(path.resolve()),
                                  errors=report['errors'])), flush=True)
            if client['registered']:
                try:
                    await self.send(client, ':lab.test NOTICE ' + client['nick'] +
                                    ' :Lab test complete: ' + report['status'].upper() +
                                    '. Report saved on PC.')
                except (OSError, asyncio.TimeoutError):
                    pass
            self.stopping.set()


async def serve(args):
    if not 60 <= args.duration <= 1800 or (not args.reception_only and not 0 <= args.baseline < args.duration - 10):
        raise ValueError('duration must be 60..1800 and leave at least 10 RTC seconds after baseline')
    if not 100 <= args.rate <= 10000:
        raise ValueError('rate must be 100..10000 bytes/s')
    lab = RtcLab(args.output, args.duration, args.baseline, args.rate, args.reception_only)
    async with await asyncio.start_server(lab.accept, args.bind, args.port, limit=512) as server:
        print(json.dumps(dict(ready=True, address=server.sockets[0].getsockname(),
                              action='Connect the diagnostic NEX and JOIN #rtctest; one run starts automatically')), flush=True)
        try:
            await lab.stopping.wait()
        finally:
            if lab.task and not lab.task.done():
                lab.task.cancel()
                await asyncio.gather(lab.task, return_exceptions=True)
            if lab.client:
                lab.client['writer'].close()
    return 0 if lab.run and lab.run['status'] == 'pass' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=16667)
    parser.add_argument('--output', type=Path, default=Path('build/rtc-single-run/results'))
    parser.add_argument('--duration', type=int, default=600)
    parser.add_argument('--baseline', type=int, default=30)
    parser.add_argument('--rate', type=int, default=4000)
    parser.add_argument('--reception-only', action='store_true',
                        help='check chat integrity and UART faults without periodic RTC calls')
    args = parser.parse_args()
    try:
        return asyncio.run(serve(args))
    except (OSError, ValueError) as exc:
        print(str(exc))
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
