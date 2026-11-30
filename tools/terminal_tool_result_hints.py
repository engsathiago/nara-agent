"""Call-local result guidance. Unknown surfaces never borrow a process-global catalog."""


def process_guidance(enabled_tools, *, actions='poll/wait/log', handoff=False):
    if 'process_manage' not in (enabled_tools or ()):
        return ('Process-control access is not established for this call. Retain the session ID; '
                'do not re-run the command or assume it has completed.')
    note = f'Use process_manage ({actions}, session_id above) to check this process.'
    if handoff:
        note += (" Before finishing, wait for it, kill it, or use process_manage(action='handoff', "
                 "session_id=..., data='<purpose>') so the parent receives its completion.")
    return note


def ci_poller_guidance(enabled_tools):
    note = ''
    if 'skill_view' in (enabled_tools or ()):
        note = (" Load skill_view(name='github/nara-agent-dev', file_path='references/green-ci-policy.md') "
                'for the verbatim snippets.')
    return note + ' ' + process_guidance(enabled_tools, actions='log')


def spill_guidance(path, total_chars, env_type, enabled_tools, host_local=False):
    note = ('Output exceeded the capture window (head+tail shown). '
            f'Full output ({total_chars:,} chars) saved on the Nara host to {path}. ')
    # The collector persists stdout beside the client, not inside the terminal backend.
    # A host path is not evidence of a mount in Docker/SSH/plugin environments.
    if env_type != 'local' or host_local:
        return note + ('This host path is not established as accessible to subsequent tools in the configured backend; '
                       'do not re-run the command.')
    readers = []
    if 'search_files' in (enabled_tools or ()):
        readers.append('search it with search_files')
    if 'read_file' in (enabled_tools or ()):
        readers.append('page it with read_file')
    if readers:
        return note + 'You can ' + ' or '.join(readers) + ' instead of re-running the command.'
    return note + ('No dedicated file reader is established for this call. Use a shell only if its filesystem is known '
                   'to be this same host; do not re-run the original command.')


def promoted_note(result_json, requested_timeout, cap, enabled_tools):
    import json

    try:
        data = json.loads(result_json)
    except (TypeError, ValueError):
        return result_json
    if not isinstance(data, dict) or data.get('error'):
        return result_json
    delivery = ('Its completion (exit code + output tail) arrives as a notification. '
                if data.get('notify_on_complete') else 'This session cannot receive completion notifications. ')
    data['promoted_from_foreground'] = (
        f'Requested foreground timeout {requested_timeout}s exceeds the {cap}s cap, so this command was started as a '
        'tracked background process instead of being refused. Do NOT re-run it. '
        + delivery + process_guidance(enabled_tools))
    return json.dumps(data, ensure_ascii=False)


def pty_disabled_note(enabled_tools):
    note = ('PTY disabled for this command because it expects piped stdin/EOF '
            '(for example gh auth login --with-token).')
    if 'process_manage' in (enabled_tools or ()):
        note += " For local background processes, call process_manage(action='close') after writing so it receives EOF."
    return note


def code_argument_note(enabled_tools):
    note = "terminal received a 'code' parameter, but it requires a shell command in 'command'. "
    if 'execute_code' in (enabled_tools or ()):
        note += 'Use execute_code(code=...) for Python; for shell, '
    return note + 'retry as terminal(command=...).'


def foreground_pty_note(enabled_tools):
    note = ('pty requires background=true (a PTY session needs a tracked background process). '
            'Retry as terminal(command=..., background=true, pty=true). ')
    if 'process_manage' in (enabled_tools or ()):
        return note + 'After starting it, use process_manage (write/submit) with the returned session_id.'
    return note + 'Process-control access is not established for this call.'
