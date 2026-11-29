"""One model, one ZIP case, one disposable Nara profile."""

import json
import logging
from pathlib import Path
import sys

from plugins.mission_control.study_oracle_zip import execute_case


def evaluate(request):
    return execute_case({'case': request['case']}, {
        'model': request['model'], 'base_url': request['base_url'],
        'runtime_root': request['runtime_root'], 'runtime_identity': request['runtime_identity'],
    })


def main():
    request = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
    try:
        result = evaluate(request)
        receipt = {'status': 'scored', 'score': result['score'],
                   'artifact_paths': result['artifact_paths']}
    except Exception as exc:
        logging.getLogger(__name__).exception("native benchmark worker failed")
        receipt = {'status': 'unscored', 'error_type': type(exc).__name__,
                   'reason': str(exc)[-2000:]}
    Path('worker-result.json').write_text(json.dumps(receipt, ensure_ascii=False, sort_keys=True), encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0 if receipt['status'] == 'scored' else 1


if __name__ == '__main__':
    raise SystemExit(main())
