"""Small evidence-based mappings; these are candidates, never attribution."""
import shlex


def classify(command):
    try:
        parts = shlex.split(command)
    except ValueError:
        return []
    if not parts:
        return []
    cmd = parts[0]
    rules = []
    if cmd in ('uname', 'hostname') or (cmd == 'cat' and '/etc/os-release' in parts):
        rules.append(('T1082', 'System Information Discovery', 'Discovery', 'high'))
    if cmd in ('whoami', 'id'):
        rules.append(('T1033', 'System Owner/User Discovery', 'Discovery', 'high'))
    if cmd in ('ls', 'find', 'pwd'):
        rules.append(('T1083', 'File and Directory Discovery', 'Discovery', 'medium'))
    if cmd == 'ps':
        rules.append(('T1057', 'Process Discovery', 'Discovery', 'high'))
    if cmd in ('cat', 'head', 'tail', 'find', 'ls') and any(x in command for x in ('.env', '.aws', 'credentials')):
        rules.append(('T1552.001', 'Credentials In Files', 'Credential Access', 'medium'))
    return [(tid, name, tactic, command, confidence) for tid, name, tactic, confidence in rules]
