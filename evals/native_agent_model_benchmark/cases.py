"""Frozen representative ZIP tasks for native terminal route measurement."""

from plugins.mission_control.study_oracle_zip import members


CASES = (
    {'case_id': 'flat', 'members': [
        {'name': 'a.txt', 'text': 'one'},
        {'name': 'z.json', 'text': '{"ok": true}'},
    ]},
    {'case_id': 'nested_unicode', 'members': [
        {'name': 'docs/', 'text': ''},
        {'name': 'docs/ação.txt', 'text': 'café🙂'},
        {'name': 'root.txt', 'text': 'x'},
    ]},
    {'case_id': 'multiple_directories', 'members': [
        {'name': 'src/', 'text': ''},
        {'name': 'src/lib/', 'text': ''},
        {'name': 'src/lib/main.py', 'text': 'print(1)'},
        {'name': 'src/README.md', 'text': 'hello'},
    ]},
)


def validate_cases(cases):
    if not isinstance(cases, (tuple, list)) or not 1 <= len(cases) <= 10:
        raise ValueError('native model benchmark requires 1-10 cases')
    names = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {'case_id', 'members'}:
            raise ValueError('native model benchmark case requires case_id and members')
        identity = case['case_id']
        if not isinstance(identity, str) or not identity or identity in names:
            raise ValueError('native model benchmark case IDs must be distinct and nonempty')
        names.add(identity)
        members({'members': case['members']})
    return list(cases)
