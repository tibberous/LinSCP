#!/usr/bin/env python3
from __future__ import annotations
import argparse, importlib.util, json, sys
from pathlib import Path


def load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'cannot load {path}')
    module = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = module  # monkeypatch-ok: isolated detector module loading
    spec.loader.exec_module(module)
    return module


def main() -> int:
    ap=argparse.ArgumentParser()
    ap.add_argument('--module', required=True)
    ap.add_argument('--file', required=True)
    args=ap.parse_args()
    module=load(Path(args.module).resolve())
    findings=module.analyze_file(str(Path(args.file).resolve()))
    rows=[]
    for f in findings:
        render=getattr(f,'render',None)
        rows.append({
            'file': str(getattr(f,'file','')),
            'line': int(getattr(f,'line',0) or 0),
            'col': int(getattr(f,'col',0) or 0),
            'kind': str(getattr(f,'kind','')),
            'confidence': int(getattr(f,'confidence',0) or 0),
            'render': render() if callable(render) else str(f),
        })
    print(json.dumps(rows))
    return 0
if __name__=='__main__':
    raise SystemExit(main())
