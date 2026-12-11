"""Controlled IRC traffic for SpecTalkZX; stdlib only. See docs/irc-lab.md."""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import socket
import time
import uuid
import zlib


SERVER = 'lab.test'
SCENARIOS = ('burst', 'motd', 'names', 'mentions', 'private', 'keepalive', 'server')


def parse_line(line):
    if line.startswith(':'):
        _, _, line = line.partition(' ')
    head, sep, trailing = line.partition(' :')
    parts = head.split()
    if sep:
        parts.append(trailing)
    return (parts[0].upper(), parts[1:]) if parts else ('', [])


def wire(line):
    if '\r' in line or '\n' in line or '\0' in line:
        raise ValueError('embedded control character')
    data = (line + '\r\n').encode('ascii')
    if len(data) > 512:
        raise ValueError('IRC line exceeds 512 bytes')
    return data


def payload(scenario, index, nick, channel, pad):
    body = f'seq={index:06d} ' + 'x' * pad
    if scenario == 'burst':
        return f':Alice!u@lab PRIVMSG {channel} :{body}'
    if scenario == 'motd':
        return f':{SERVER} 372 {nick} :- {body}'
    if scenario == 'names':
        return f':{SERVER} 353 {nick} = {channel} :alice bob ' + ' '.join(
            f'user{index:05d}{j}' for j in range(8))
    if scenario == 'private':
        return f':Alice!u@lab PRIVMSG {nick} :{body}'
    if scenario == 'mentions':
        command, text = (
            ('PRIVMSG', f'{nick}: plain mention'),
            ('NOTICE', f'{nick}: no mention alert'),
            ('PRIVMSG', f'\x01ACTION waves to {nick}\x01'),
            ('NOTICE', f'\x01ACTION waves to {nick}\x01'),
            ('PRIVMSG', '\x01ACTION waves to everyone\x01'),
            ('PRIVMSG', '\x01VERSION\x01'),
            ('PRIVMSG', f'\x01PING {nick}\x01'),
            ('PRIVMSG', 'ordinary text without a mention'),
        )[index % 8]
        return f':Alice!u@lab {command} {channel} :{text}'
    if scenario == 'server':
        # Window 0 lines (server NOTICE, service NOTICE, WALLOPS), then a channel line.
        return (f':{SERVER} NOTICE {nick} :*** {body}',
                f':NickServ!services@lab NOTICE {nick} :{body}',
                f':{SERVER} WALLOPS :{body}',
                f':Alice!u@lab PRIVMSG {channel} :{body}')[index % 4]
    return None  # keepalive sends only measured PINGs


def options(request):
    result = dict(scenario='burst', count=100, rate=2000, ping_every=5,
                  pad=60, fragment=0, settle=5.0, timeout=120.0,
                  channel='#test', label='')
    unknown = set(request) - set(result) - {'action'}
    if unknown:
        raise ValueError('unknown options: ' + ', '.join(sorted(unknown)))
    result.update({k: v for k, v in request.items() if k != 'action'})
    if result['scenario'] not in SCENARIOS:
        raise ValueError('unknown scenario')
    for key, low, high in (('count', 1, 100000), ('rate', 0, 10000000),
                           ('ping_every', 1, 100000), ('pad', 0, 350),
                           ('fragment', 0, 512)):
        if type(result[key]) is not int or not low <= result[key] <= high:
            raise ValueError(f'{key} must be an integer in {low}..{high}')
    for key, low, high in (('settle', 0.01, 300), ('timeout', 0.1, 3600)):
        if type(result[key]) not in (int, float) or not low <= result[key] <= high:
            raise ValueError(f'{key} must be in {low}..{high} seconds')
    if not isinstance(result['channel'], str) or not re.fullmatch(r'#[A-Za-z0-9_-]{1,20}', result['channel']):
        raise ValueError('channel must be # followed by 1..20 letters/digits/_/-')
    if not isinstance(result['label'], str) or len(result['label']) > 200:
        raise ValueError('label must be text of at most 200 characters')
    return result


class Lab:
    def __init__(self, output, startup_count=0):
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.client = None
        self.task = None
        self.run = None
        self.pending = {}
        self.replies = set()
        self.latencies = []
        self.stopping = asyncio.Event()
        self.startup_count = startup_count

    def status(self):
        client = self.client
        return dict(client=None if client is None else {
            'peer': client['peer'], 'nick': client['nick'],
            'registered': client['registered'], 'channels': sorted(client['channels']),
            'commands': dict(client['commands'])},
            running=self.task is not None and not self.task.done(), run=self.run)

    async def send(self, client, line, measured=False, fragment=0):
        data = wire(line)
        async with client['lock']:
            try:
                for offset in range(0, len(data), fragment or len(data)):
                    part = data[offset:offset + (fragment or len(data))]
                    client['writer'].write(part)
                    async with asyncio.timeout(5):
                        await client['writer'].drain()
                    if measured:
                        self.run['bytes_accepted'] += len(part)
                    if fragment:
                        await asyncio.sleep(0.001)
            except (asyncio.CancelledError, OSError, asyncio.TimeoutError):
                # A cancelled fragment/drain may leave half a line on the wire.
                client['registered'] = False
                client['writer'].transport.abort()
                raise
        if measured:
            self.run['lines_sent'] += 1
        await asyncio.sleep(0)  # drain may return immediately; keep control/reader responsive

    async def accept(self, reader, writer):
        if self.client is not None:
            writer.close()
            await writer.wait_closed()
            return
        writer.get_extra_info('socket').setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        writer.get_extra_info('socket').setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client = dict(writer=writer, lock=asyncio.Lock(), nick='', user=False,
                      registered=False, channels=set(), commands=Counter(),
                      peer=writer.get_extra_info('peername')[0])
        self.client = client
        try:
            while raw := await reader.readline():
                if len(raw) > 512 or not raw.endswith(b'\n'):
                    raise ValueError('invalid client line length/framing')
                command, args = parse_line(raw.decode('ascii', errors='replace').rstrip('\r\n'))
                # Store command counts only: PASS, authentication and chat bodies stay private.
                if len(client['commands']) < 64 or command in client['commands']:
                    client['commands'][command] += 1
                if command == 'NICK' and args:
                    if not re.fullmatch(r'[A-Za-z_\[\]{}\\`^][A-Za-z0-9_\[\]{}\\`^|-]{0,14}', args[0]):
                        await self.send(client, f':{SERVER} 432 * :Invalid test nickname')
                        continue
                    old = client['nick']
                    client['nick'] = args[0]
                    if client['registered']:
                        await self.send(client, f':{old}!u@lab NICK :{args[0]}')
                elif command == 'USER':
                    client['user'] = True
                elif command == 'PING' and args:
                    await self.send(client, f':{SERVER} PONG {SERVER} :{args[-1]}')
                elif command == 'PONG' and args and self.task and not self.task.done():
                    token = args[-1]
                    if token in self.pending:
                        if token in self.replies:
                            self.run['duplicates'] += 1
                        else:
                            self.replies.add(token)
                            self.latencies.append(time.monotonic() - self.pending[token])
                            self.run['pongs'] = len(self.replies)
                    elif len(args) > 1:
                        # "PONG <server>" alone is the client's unasked PONG, sent
                        # when it drops received lines unread; a reply carries a token.
                        self.run['unexpected_pongs'] += 1
                elif command == 'JOIN' and args and client['registered']:
                    for channel in args[0].split(',')[:10]:
                        if not re.fullmatch(r'#[A-Za-z0-9_-]{1,20}', channel):
                            continue
                        if len(client['channels']) >= 10 and channel not in client['channels']:
                            continue
                        client['channels'].add(channel)
                        await self.send(client, f":{client['nick']}!u@lab JOIN :{channel}")
                        await self.names(client, channel)
                elif command == 'PART' and args:
                    for channel in args[0].split(','):
                        if channel in client['channels']:
                            client['channels'].remove(channel)
                            await self.send(client, f":{client['nick']}!u@lab PART {channel}")
                elif command == 'NAMES' and args and args[0] in client['channels']:
                    await self.names(client, args[0])
                elif command == 'QUIT':
                    break
                if client['nick'] and client['user'] and not client['registered']:
                    client['registered'] = True
                    await self.send(client, f":{SERVER} 001 {client['nick']} :SpecTalkZX test laboratory")
                    await self.send(client, f":{SERVER} 005 {client['nick']} NETWORK=SpecTalkLab CHANTYPES=# PREFIX=(ov)@+ :supported")
                    if self.startup_count:
                        await self.command(dict(action='run', scenario='motd', count=self.startup_count, rate=0))
                    else:
                        await self.send(client, f":{SERVER} 376 {client['nick']} :End of MOTD")
                self.received(client, command, args)
        except (OSError, ValueError, asyncio.TimeoutError):
            pass
        finally:
            if self.task and not self.task.done():
                self.task.cancel('client disconnected')
                await asyncio.gather(self.task, return_exceptions=True)
            self.client = None
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    def received(self, client, command, args):
        """Optional diagnostic observer; authentication/chat bodies are not retained."""

    async def names(self, client, channel):
        await self.send(client, f":{SERVER} 353 {client['nick']} = {channel} :{client['nick']} alice bob")
        await self.send(client, f":{SERVER} 366 {client['nick']} {channel} :End of NAMES")

    async def execute(self, client, config):
        started = time.monotonic()
        report = self.run
        self.pending, self.replies, self.latencies = {}, set(), []

        async def send(line):
            await self.send(client, line, True, config['fragment'])
            if config['rate']:
                await asyncio.sleep(max(0, report['bytes_accepted'] / config['rate'] - (time.monotonic() - started)))

        async def ping():
            stem = f"L{report['id']}-{len(self.pending):06d}"
            token = f'{stem}-{zlib.crc32(stem.encode()):08x}'
            self.pending[token] = time.monotonic()
            await send('PING :' + token)
            report['pings_sent'] += 1

        try:
            async with asyncio.timeout(config['timeout']):
                nick, channel = client['nick'], config['channel']
                if config['scenario'] == 'motd':
                    await send(f':{SERVER} 375 {nick} :- Test MOTD')
                for index in range(config['count']):
                    line = payload(config['scenario'], index, nick, channel, config['pad'])
                    if line:
                        await send(line)
                    if config['scenario'] == 'keepalive' or (index + 1) % config['ping_every'] == 0:
                        await ping()
                if config['scenario'] == 'motd':
                    await send(f':{SERVER} 376 {nick} :End of MOTD')
                elif config['scenario'] == 'names':
                    await send(f':{SERVER} 366 {nick} {channel} :End of NAMES')
                await ping()  # final marker covers the tail even when count < ping_every
                report['sending_complete'] = True
                report['sending_seconds'] = round(time.monotonic() - started, 3)
                deadline = time.monotonic() + config['settle']
                while len(self.replies) < len(self.pending) and time.monotonic() < deadline:
                    await asyncio.sleep(0.02)
                report['status'] = ('pass' if len(self.replies) == len(self.pending)
                                    and not report['unexpected_pongs'] and not report['duplicates'] else 'fail')
        except asyncio.CancelledError as exc:
            report.update(status='incomplete', reason=str(exc) or 'stopped')
        except (OSError, asyncio.TimeoutError) as exc:
            report.update(status='incomplete', reason=type(exc).__name__)
        finally:
            report['elapsed_seconds'] = round(time.monotonic() - started, 3)
            report['unanswered_tokens'] = sorted(set(self.pending) - self.replies)
            report['latency_ms_max'] = round(max(self.latencies, default=0) * 1000, 2)
            report['latency_ms_mean'] = round(sum(self.latencies) / max(1, len(self.latencies)) * 1000, 2)
            report['bytes_per_second'] = round(report['bytes_accepted'] / max(0.001, time.monotonic() - started))
            report['scope'] = 'PING/PONG transport only; rendering, inbox, UART timing and hardware state require independent checks'
            path = self.output / (report['id'] + '.json')
            report['report_path'] = str(path.resolve())
            path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
            print(json.dumps(report), flush=True)

    async def command(self, request):
        if not isinstance(request, dict):
            raise ValueError('expected a JSON object')
        action = request.get('action')
        if action == 'run':
            config = options(request)
            if self.task and not self.task.done():
                raise ValueError('a scenario is already running; stop it first')
            if not self.client or not self.client['registered']:
                raise ValueError('no registered IRC client')
            if config['scenario'] in ('burst', 'names', 'mentions', 'server') and config['channel'] not in self.client['channels']:
                raise ValueError('client must JOIN ' + config['channel'] + ' first')
            self.run = dict(id=uuid.uuid4().hex[:12], started_utc=datetime.now(timezone.utc).isoformat(),
                            config=config, nick=self.client['nick'], peer=self.client['peer'],
                            status='running', bytes_accepted=0, lines_sent=0, pings_sent=0,
                            pongs=0, duplicates=0, unexpected_pongs=0, sending_complete=False)
            self.task = asyncio.create_task(self.execute(self.client, config))
            await asyncio.sleep(0)  # start its finally/report path before stop can cancel it
        elif action in ('stop', 'shutdown'):
            if self.task and not self.task.done():
                self.task.cancel('operator stopped run')
                await asyncio.gather(self.task, return_exceptions=True)
            if action == 'shutdown':
                self.stopping.set()
        elif action != 'status':
            raise ValueError('unknown action')
        return self.status()

    async def control(self, reader, writer):
        try:
            request = json.loads(await asyncio.wait_for(reader.readline(), 3))
            response = dict(ok=True, **await self.command(request))
        except (ValueError, TypeError, asyncio.TimeoutError) as exc:
            response = dict(ok=False, error=str(exc))
        try:
            writer.write((json.dumps(response) + '\n').encode())
            await asyncio.wait_for(writer.drain(), 3)
        except (OSError, asyncio.TimeoutError):
            pass
        finally:
            writer.close()
            await writer.wait_closed()


async def serve(args):
    if not 0 <= args.startup_motd_lines <= 100000:
        raise ValueError('startup-motd-lines must be in 0..100000')
    lab = Lab(args.output, args.startup_motd_lines)
    async with await asyncio.start_server(lab.accept, args.bind, args.port, limit=512) as irc:
        async with await asyncio.start_server(lab.control, '127.0.0.1', args.control_port, limit=4096) as control:
            print(json.dumps(dict(ready=True, irc=irc.sockets[0].getsockname(),
                                  control=control.sockets[0].getsockname())), flush=True)
            try:
                await lab.stopping.wait()
            finally:
                await lab.command({'action': 'stop'})
                if lab.client:
                    lab.client['writer'].close()


async def query(port, data):
    # A maximum-sized failed run can contain 100001 unanswered tokens.
    reader, writer = await asyncio.wait_for(asyncio.open_connection('127.0.0.1', port, limit=8 * 1024 * 1024), 3)
    try:
        writer.write((json.dumps(data) + '\n').encode())
        await writer.drain()
        return json.loads(await asyncio.wait_for(reader.readline(), 10))
    finally:
        writer.close()
        await writer.wait_closed()


async def request(args):
    if args.action == 'wait':
        async with asyncio.timeout(args.timeout):
            while True:
                response = await query(args.control_port, {'action': 'status'})
                if not response['ok'] or not response['running']:
                    break
                await asyncio.sleep(0.1)
        print(json.dumps(response, indent=2))
        verdict = (response.get('run') or {}).get('status')
        return 0 if verdict == 'pass' else 1 if verdict == 'fail' else 2
    data = vars(args).copy()
    data.pop('control_port')
    response = await query(args.control_port, data)
    print(json.dumps(response, indent=2))
    return 0 if response['ok'] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    server = sub.add_parser('serve')
    server.add_argument('--bind', default='127.0.0.1')
    server.add_argument('--port', type=int, default=6667)
    server.add_argument('--control-port', type=int, default=7668)
    server.add_argument('--output', type=Path, default=Path('build/irc-lab'))
    server.add_argument('--startup-motd-lines', type=int, default=0,
                        help='run a full-speed measured MOTD during registration')
    for action in ('status', 'stop', 'shutdown', 'run', 'wait'):
        child = sub.add_parser(action)
        child.add_argument('--control-port', type=int, default=7668)
        if action == 'wait':
            child.add_argument('--timeout', type=float, default=180)
        if action == 'run':
            child.add_argument('scenario', choices=SCENARIOS)
            for name in ('count', 'rate', 'ping-every', 'pad', 'fragment'):
                child.add_argument('--' + name, type=int, default=argparse.SUPPRESS)
            for name in ('settle', 'timeout'):
                child.add_argument('--' + name, type=float, default=argparse.SUPPRESS)
            child.add_argument('--channel', default='#test')
            child.add_argument('--label', default='')
    args = parser.parse_args()
    try:
        return asyncio.run(serve(args) if args.action == 'serve' else request(args)) or 0
    except (OSError, ValueError, asyncio.TimeoutError) as exc:
        print(json.dumps(dict(ok=False, error=str(exc))))
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
