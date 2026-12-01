"""Parse subtitle data without treating its content as instructions."""
from html import unescape
from pathlib import Path
import json
import math
import re


_STAMP = r'(?:\d+:)?\d{2}:\d{2}[,.]\d+'
_TIMING = re.compile(r'(' + _STAMP + r')\s*-->\s*(' + _STAMP + r')')


def _timestamp(value):
    parts = value.replace(',', '.').split(':')
    if len(parts) == 2:
        parts.insert(0, '0')
    hours, minutes, seconds = parts
    if int(minutes) >= 60 or float(seconds) >= 60:
        raise ValueError(f'Invalid subtitle timestamp: {value}')
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _clean(text):
    return unescape(re.sub(r'<[^>]*>', '', text)).strip()


def _validate_segments(items):
    if not isinstance(items, list):
        raise ValueError('Captions must be a list or an object with a segments list')
    result = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f'Caption {index + 1} must be an object')
        start, end, text = item.get('start'), item.get('end'), item.get('text')
        for value in (start, end):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f'Caption {index + 1} timestamps must be finite numbers')
        if start < 0 or end <= start:
            raise ValueError(f'Caption {index + 1} must satisfy 0 <= start < end')
        if not isinstance(text, str):
            raise ValueError(f'Caption {index + 1} text must be a string')
        text = _clean(text)
        if text:
            result.append({'start': float(start), 'end': float(end), 'text': text})
    return sorted(result, key=lambda cue: (cue['start'], cue['end']))


def parse_captions(path: Path, mode='auto') -> list[dict]:
    if mode not in ('auto', 'manual', 'rolling'):
        raise ValueError('Caption mode must be auto, manual, or rolling')
    if Path(path).suffix.lower() not in ('.srt', '.vtt', '.json'):
        raise ValueError('Unsupported captions format; use SRT, VTT, or JSON')
    text = Path(path).read_text(encoding='utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
    if Path(path).suffix.lower() == '.json':
        payload = json.loads(text)
        return _validate_segments(payload.get('segments') if isinstance(payload, dict) else payload)
    segments = []
    rolling = mode == 'rolling' or (mode == 'auto' and re.search(r'<\d{2}:\d{2}(?::\d{2})?\.\d+>', text))
    previous_lines = []
    previous_end = -1.0
    for block in re.split(r'\n\n+', text):
        lines = block.split('\n')
        if lines[0].startswith(('NOTE', 'STYLE', 'REGION')):
            continue
        if '-->' not in block and block.strip() and not block.startswith('WEBVTT'):
            raise ValueError('Malformed subtitle block: missing timestamp arrow')
        for index, line in enumerate(lines):
            match = _TIMING.match(line)
            if '-->' in line and match is None:
                raise ValueError(f'Invalid subtitle timing: {line}')
            if match:
                start, end = _timestamp(match[1]), _timestamp(match[2])
                if end <= start:
                    raise ValueError('Subtitle end must be greater than start')
                body = _clean('\n'.join(lines[index + 1:]))
                current_lines = [part.strip() for part in body.split('\n') if part.strip()]
                new_lines = current_lines
                if rolling and start <= previous_end + 0.15:
                    for overlap in range(min(len(previous_lines), len(current_lines)), 0, -1):
                        if previous_lines[-overlap:] == current_lines[:overlap]:
                            # An identical substantial cue can be a genuine repeated utterance.
                            if overlap == len(current_lines) and end - start > 0.05:
                                break
                            new_lines = current_lines[overlap:]
                            break
                if body:
                    previous_lines, previous_end = current_lines, end
                if new_lines:
                    segments.append({'start': start, 'end': end, 'text': '\n'.join(new_lines) if rolling else body})
                break
    return segments


def _srt_timestamp(seconds):
    millis = round(seconds * 1000)
    hours, rest = divmod(millis, 3600000)
    minutes, rest = divmod(rest, 60000)
    seconds, millis = divmod(rest, 1000)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}'


def clip_srt(segments, start, end) -> str:
    _validate_segments([{'start': start, 'end': end, 'text': 'range'}])
    cues = []
    for segment in _validate_segments(segments):
        left = max(start, segment['start'])
        right = min(end, segment['end'])
        if right <= left or round((right - start) * 1000) <= round((left - start) * 1000):
            continue
        cues.append(f"{len(cues) + 1}\n{_srt_timestamp(left - start)} --> {_srt_timestamp(right - start)}\n{segment['text']}\n\n")
    return ''.join(cues)
