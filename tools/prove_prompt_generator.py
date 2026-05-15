#!/usr/bin/env python3
"""Launch-day proof that Prompt can generate ChatGPT-ready prompts.

This script is intentionally dependency-light: it does not import PySide6 or
SQLAlchemy. It validates the workflow markdown, the generated prompt assembly
contract, and the release-runtime cache hygiene that keeps stale previous prompt
state out of handoff/build zips.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

RUNTIME_TOKEN_RE = re.compile(r'__PROMPT_RUNTIME_[A-Z_]+__')
BROKEN_JSON_RE = re.compile(r'"(?:promptTitle|task|context|previousPrompt|doctypeText)"\s*:\s*""')
STALE_MARKERS = (
    '[HANDBOOK]',
    'Azure OpenAI — Environment Handbook',
    'Congratulations! You are fully-configured!',
    'Prompt_CWV_',
    'C:\\Prompt',
)


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def read_text(path: Path) -> str:
    return path.read_text(encoding='utf-8', errors='replace')


def trim(value: Any) -> str:
    return str(value or '').strip()


def strip_inline_markdown(text: str) -> str:
    value = str(text or '')
    value = re.sub(r'`([^`]+)`', r'\1', value)
    value = re.sub(r'\*\*([^*]+)\*\*', r'\1', value)
    value = re.sub(r'(^|[^*])\*([^*]+)\*(?!\*)', r'\1\2', value)
    value = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1', value)
    return value.strip()


def parse_workflow_markdown(text: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    title_set = False
    for raw in str(text or '').replace('\r\n', '\n').split('\n'):
        line = raw.strip()
        if not line:
            continue
        if line.startswith('/*') or line.endswith('*/'):
            # Block comments are documentation, not prompt instructions.
            continue
        if re.match(r'^(//|#)\s*$', line):
            continue
        if line.startswith('//'):
            continue
        if line.startswith('# '):
            if not title_set:
                title_set = True
                blocks.append({'type': 'title', 'text': line[2:].strip()})
            else:
                blocks.append({'type': 'heading', 'text': line[2:].strip()})
            continue
        if line == '--' or re.match(r'^---+$', line):
            continue
        m = re.match(r'^(?:[-*+]\s*)?\[(x|X| )?\]\s*(.+)$', line)
        if m:
            blocks.append({'type': 'checkbox', 'checked': (m.group(1) or '').lower() == 'x', 'text': strip_inline_markdown(m.group(2))})
            continue
        m = re.match(r'^(?:[-*+]\s*)?\[(o|O|0)\]\s*(.+)$', line)
        if m:
            blocks.append({'type': 'radio', 'checked': m.group(1) == 'O', 'text': strip_inline_markdown(m.group(2))})
            continue
        m = re.match(r'^[-*+]\s+(.+)$', line)
        if m:
            blocks.append({'type': 'passive', 'text': strip_inline_markdown(m.group(1))})
            continue
        m = re.match(r'^\d+\.\s+(.+)$', line)
        if m:
            blocks.append({'type': 'passive', 'text': strip_inline_markdown(m.group(1))})
            continue
        blocks.append({'type': 'passive', 'text': strip_inline_markdown(line)})
    return blocks


def build_chatgpt_prompt(workflow_text: str, *, task: str, context: str, doctype: str) -> dict[str, Any]:
    blocks = parse_workflow_markdown(workflow_text)
    checked = [b['text'] for b in blocks if b.get('type') in {'checkbox', 'radio'} and b.get('checked') and b.get('text')]
    passive = [b['text'] for b in blocks if b.get('type') in {'passive', 'heading'} and b.get('text')]
    parts: list[str] = []
    if trim(task):
        parts.append(trim(task))
    if checked:
        parts.append('Instructions:\n- ' + '\n- '.join(checked))
    if passive:
        parts.append('Workflow Markdown:\n- ' + '\n- '.join(passive))
    if trim(context):
        parts.append(trim(context))
    if trim(doctype):
        parts.append('Doctype:\n' + trim(doctype))
    final = '\n\n'.join(parts).strip()
    return {'prompt': final, 'checked': checked, 'passive': passive, 'blocks': blocks}


def runtime_cache_findings(root: Path) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    patterns = ('generated/*.html', 'generated/source_viewer_debug/*.html', 'workflows/**/_preview_workflow.html', 'workflows/**/_runtime_prompt.html')
    for pattern in patterns:
        for path in sorted(root.glob(pattern)):
            if not path.is_file():
                continue
            text = read_text(path)
            reasons: list[str] = []
            if RUNTIME_TOKEN_RE.search(text):
                reasons.append('unresolved-runtime-token')
            if BROKEN_JSON_RE.search(text):
                reasons.append('broken-doubled-json-runtime-data')
            for marker in STALE_MARKERS:
                if marker in text:
                    reasons.append(f'stale-marker:{marker}')
            if path.name in {'_preview_workflow.html', '_runtime_prompt.html'} and 'window.PromptRuntimeData' in text:
                reasons.append('volatile-workflow-runtime-cache-present')
            if reasons:
                data = path.read_bytes()
                findings.append({'path': str(path.relative_to(root)), 'bytes': len(data), 'md5': md5_bytes(data), 'reasons': sorted(set(reasons))})
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default='.')
    parser.add_argument('--out', default='logs/prompt_generator_proof.log')
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    workflows = sorted(path for path in (root / 'workflows').rglob('*.md') if path.is_file())
    if not workflows:
        raise RuntimeError(f'No workflow markdown files found under {root / "workflows"}')
    doctype_path = root / 'doctypes' / '03_codebot_doctype.md'
    doctype = read_text(doctype_path) if doctype_path.exists() else 'Use careful, direct ChatGPT/codebot output.'
    sample_task = 'Review this launch build and produce a practical ChatGPT-ready answer.'
    sample_context = 'This is a Prompt launch-day generator smoke test. Preserve constraints, surface failures, and be specific.'
    workflow_results: list[dict[str, Any]] = []
    failures: list[str] = []
    for workflow in workflows:
        text = read_text(workflow)
        built = build_chatgpt_prompt(text, task=sample_task, context=sample_context, doctype=doctype)
        prompt = built['prompt']
        checks = {
            'non_empty': bool(prompt.strip()),
            'contains_task': sample_task in prompt,
            'contains_doctype': 'Doctype:' in prompt,
            'no_runtime_tokens': not bool(RUNTIME_TOKEN_RE.search(prompt)),
            'no_broken_double_json': not bool(BROKEN_JSON_RE.search(prompt)),
            'chatgpt_ready_sections': 'Instructions:' in prompt or 'Workflow Markdown:' in prompt,
        }
        ok = all(checks.values())
        if not ok:
            failures.append(f'{workflow.relative_to(root)} failed checks {checks}')
        workflow_results.append({
            'workflow': str(workflow.relative_to(root)),
            'bytes': workflow.stat().st_size,
            'md5': md5_bytes(workflow.read_bytes()),
            'prompt_chars': len(prompt),
            'checked_instruction_count': len(built['checked']),
            'passive_line_count': len(built['passive']),
            'checks': checks,
            'sample_prompt_preview': prompt[:900],
        })
    cache_findings = runtime_cache_findings(root)
    if cache_findings:
        failures.append(f'unsafe generated/runtime cache artifacts remain: {len(cache_findings)}')
    proof = {
        'created_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'root': str(root),
        'workflow_count': len(workflows),
        'workflow_results': workflow_results,
        'runtime_cache_findings': cache_findings,
        'failures': failures,
        'ok': not failures,
    }
    out = root / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('PROMPT-GENERATOR-PROOF ' + json.dumps(proof, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'ok': proof['ok'], 'workflow_count': len(workflows), 'runtime_cache_findings': len(cache_findings), 'out': str(out)}, indent=2))
    return 0 if proof['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
