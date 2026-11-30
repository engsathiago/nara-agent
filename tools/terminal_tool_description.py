"""Render terminal guidance from the directly exposed, session-stable tool surface."""

import copy


_FILE_ALTERNATIVES = (
    ('read_file', 'cat/head/tail'), ('search_files', 'grep/find/ls'),
    ('patch', 'sed/awk'), ('write_file', 'echo/heredoc'),
)


def _joined(values):
    return ', '.join(values[:-1]) + ' and ' + values[-1] if len(values) > 1 else values[0]


def terminal_description(available):
    alternatives = [(name, commands) for name, commands in _FILE_ALTERNATIVES if name in available]
    file_hint = ('Use ' + _joined([name for name, _ in alternatives]) + ' instead of '
                 + _joined([commands for _, commands in alternatives]) + '. ' if alternatives else
                 'Use shell commands for file operations when no dedicated file tool is exposed. ')
    jobs = ' and manage jobs with process_manage' if 'process_manage' in available else ''
    return ('Run shell commands on the OS/shell/backend named in your environment section. The working directory, '
            'files and exported variables persist between calls: activate a virtualenv or export once, not before every command.\n\n'
            + file_hint + 'Output is auto-truncated with the full text saved to a file; never pipe through head/tail to shorten it.\n\n'
            'Foreground (default) returns as soon as the command finishes. To wait a fixed time, run the wait in the '
            'foreground; never background a sleep or polling loop. Background is only for commands that must keep '
            'running after this call returns; health-check a server in a separate call' + jobs + '. When a command '
            'changes directory, trust the result\'s "cwd" instead of prefixing later commands with cd.\n')


def terminal_pty_description(available):
    control = '; drive it with process_manage write/submit' if 'process_manage' in available else ''
    return 'With background=true: pseudo-terminal for interactive CLIs (REPLs, coding agents)' + control + '. Local backend only.'


def render_terminal_schema(definition, available):
    rendered = copy.deepcopy(definition)
    function = rendered['function']
    function['description'] = terminal_description(available)
    properties = function.get('parameters', {}).get('properties', {})
    if 'pty' in properties:
        properties['pty']['description'] = terminal_pty_description(available)
    return rendered


def render_terminal_surface(definitions):
    """Apply the same dynamic renderer after agent drops or deferred-tool assembly."""
    available = {tool['function']['name'] for tool in definitions}
    return [render_terminal_schema(tool, available) if tool['function']['name'] == 'terminal' else tool
            for tool in definitions]
