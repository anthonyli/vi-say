# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""Record exact tool inputs in the production project before dispatch."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

FOLDER = '提示词'
INDEX = '调用记录.json'


def check_text(text):
    if not text.strip() or text.strip().lower() in {'undefined', 'null'}:
        raise ValueError('提示词原文为空或只有占位值')


def load_index(folder):
    path = folder / INDEX
    if path.is_symlink():
        raise ValueError(f'提示词记录不能使用符号链接：{path}')
    doc = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(doc, dict) or doc.get('schema') != 1 or not isinstance(doc.get('calls'), list):
        raise ValueError(f'无效的提示词调用记录：{path}')
    return doc


def write_atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def save_prompt(project, text, *, tool, purpose, references=()):
    check_text(text)
    if not tool.strip() or not purpose.strip():
        raise ValueError('请填写工具和本次调用用途')
    folder = Path(project) / FOLDER
    if folder.is_symlink():
        raise ValueError(f'提示词目录不能使用符号链接：{folder}')
    folder.mkdir(parents=True, exist_ok=True)
    raw = text.encode('utf-8')
    digest = hashlib.sha256(raw).hexdigest()
    body = folder / (digest + '.txt')
    fd = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        index = folder / INDEX
        doc = load_index(folder) if index.exists() or index.is_symlink() else {'schema': 1, 'calls': []}
        if body.exists() or body.is_symlink():
            if body.is_symlink() or body.read_bytes() != raw:
                raise ValueError(f'已有提示词正文已改变：{body}')
        else:
            write_atomic(body, raw)
        entry = {'time': datetime.now(timezone.utc).isoformat(), 'tool': tool, 'purpose': purpose,
                 'sha256': digest}
        if references:
            entry['references'] = list(references)
        doc['calls'].append(entry)
        write_atomic(index, (json.dumps(doc, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    finally:
        os.close(fd)
    return {'prompt': text, 'path': str(body.resolve()), 'sha256': digest}


def record_voice_input(output, text, engine, segment):
    output = Path(output).resolve()
    project = next((p for p in output.parents if p.parent.name in {'work', 'outputs'}), None)
    if project is None:
        project = next((p for p in output.parents if (p / 'project.json').is_file()), output.parent)
    return save_prompt(project, text, tool=engine,
                       purpose=f'配音 {output.relative_to(project)} 第 {segment} 段')['sha256']


def check_store(folder):
    """Check every invocation and unique body, including orphaned content."""
    doc = load_index(folder)
    digests = set()
    for entry in doc['calls']:
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) and entry[k].strip()
                                                  for k in ('tool', 'purpose', 'time', 'sha256')):
            raise ValueError(f'提示词调用记录缺少工具、用途、时间或哈希：{folder}')
        digest = entry['sha256']
        if not re.fullmatch(r'[0-9a-f]{64}', digest):
            raise ValueError(f'无效的提示词哈希：{folder}')
        if digest not in digests:
            body = folder / (digest + '.txt')
            if body.is_symlink() or not body.is_file():
                raise ValueError(f'缺少提示词原文：{body}')
            raw = body.read_bytes()
            check_text(raw.decode('utf-8'))
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(f'提示词原文已改变：{body}')
            digests.add(digest)
    for p in folder.glob('*.txt'):
        if re.fullmatch(r'[0-9a-f]{64}', p.stem) and p.stem not in digests:
            raise ValueError(f'提示词正文未登记：{p}')
    return digests


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('--tool', required=True)
    parser.add_argument('--purpose', required=True)
    parser.add_argument('--reference', action='append', default=[], help='Reference material and its role')
    parser.add_argument('--input', type=Path, help='UTF-8 prompt file; defaults to standard input')
    args = parser.parse_args(argv)
    raw = args.input.read_bytes() if args.input else sys.stdin.buffer.read()
    result = save_prompt(args.project, raw.decode('utf-8'), tool=args.tool, purpose=args.purpose,
                         references=args.reference)
    print(json.dumps(result, ensure_ascii=False))
