"""JSON CLI; no interactive prompts and no implicit candidate selection."""
import argparse
import json
from pathlib import Path
import sys

from . import core


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def _parser():
    parser = Parser(prog='clip-skill', description='Survey, stop for user choice, then render.')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('doctor')
    init = sub.add_parser('init')
    init.add_argument('source')
    init.add_argument('--project', required=True)
    init.add_argument('--captions')
    init.add_argument('--caption-mode', choices=('auto', 'manual', 'rolling'), default='auto')
    init.add_argument('--title')
    init.add_argument('--credit')
    init.add_argument('--language', default='id')
    commands = {}
    for command in ('context', 'survey', 'preview', 'select', 'generate', 'status'):
        commands[command] = sub.add_parser(command)
        commands[command].add_argument('--project', required=True)
    commands['context'].add_argument('--start', type=float, default=0)
    commands['context'].add_argument('--end', type=float)
    commands['context'].add_argument('--max-chars', type=int, default=12000)
    commands['context'].add_argument('--offset', type=int, default=0, help='Resume using next_offset from the preceding context page')
    commands['survey'].add_argument('--candidates', required=True)
    commands['preview'].add_argument('--id', dest='candidate_id', required=True)
    commands['select'].add_argument('--ids', nargs='+', required=True)
    commands['select'].add_argument('--user-choice', required=True)
    commands['generate'].add_argument('--preset', choices=('portrait', 'original'), default='portrait')
    commands['generate'].add_argument('--font')
    for flag, default in [('width', 1080), ('height', 1920), ('fps', 30), ('threads', 2), ('timeout', 900)]:
        commands['generate'].add_argument('--' + flag, type=int, default=default)
    verify = sub.add_parser('verify')
    verify.add_argument('file')
    verify.add_argument('--expected-duration', type=float)
    return parser


def main(argv=None):
    try:
        args = vars(_parser().parse_args(argv))
        command = args.pop('command')
        if command == 'doctor':
            result = core._rendering().doctor()
        elif command == 'verify':
            path = Path(args.pop('file')).expanduser().resolve()
            result = core._rendering().verify_video(path, **args)
        else:
            method = {'init': 'init_project', 'survey': 'import_survey'}.get(command, command)
            result = getattr(core, method)(**args)
        if result.get('ok') is False:
            print(json.dumps(result, ensure_ascii=False, allow_nan=False), file=sys.stderr)
            return 1
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except Exception as exc:
        print(json.dumps({'ok': False, 'error': str(exc), 'error_type': type(exc).__name__}, ensure_ascii=False), file=sys.stderr)
        return 2
