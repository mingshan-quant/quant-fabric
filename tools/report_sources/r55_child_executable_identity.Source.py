"""Finite observations for the report child's existing executable-path rejection."""


def _report_require_executable(configured, reported):
    if Path(reported).resolve() != Path(configured).resolve():
        error = ReportNativeFailure('INTERPRETER', 'REPORT_EXECUTABLE_BINDING')
        error.executable_operands = (configured, reported)
        raise error


def _report_child_first_failure(exc):
    failure = _native_failure(exc, 'CHILD_PRE_SEND_OR_CUSTODY')
    failure['native_send_attempted'] = None
    if (failure['stage'] == 'INTERPRETER' and failure['predicate'] == 'REPORT_EXECUTABLE_BINDING'
            and hasattr(exc, 'executable_operands')):
        failure['executable_identity'] = _report_executable_identity(*exc.executable_operands)
    return failure


def _report_executable_identity(configured, reported):
    """The failed guard compared resolved path names. These reads compare file identities after it."""
    import os

    def identity(path):
        try:
            info = os.stat(path)
        except (FileNotFoundError, NotADirectoryError):
            return 'MISSING'
        except (OSError, ValueError):
            return 'UNAVAILABLE'
        return info.st_dev, info.st_ino

    target = identity(configured)

    def relative_to_target(path):
        observed = identity(path)
        if isinstance(observed, str):
            return observed
        if isinstance(target, str):
            return 'PRESENT'
        return 'SAME_FILE' if observed == target else 'DIFFERENT_FILE'

    return {'configured': target if isinstance(target, str) else 'PRESENT',
            'reported': relative_to_target(reported) if reported else 'UNSET',
            'kernel': relative_to_target('/proc/self/exe')}


def _report_valid_executable_identity(failure):
    if 'executable_identity' not in failure:
        return True
    evidence = failure['executable_identity']
    if (failure.get('stage') != 'INTERPRETER' or failure.get('predicate') != 'REPORT_EXECUTABLE_BINDING'
            or failure.get('native_send_attempted') is not None
            or type(evidence) is not dict or set(evidence) != {'configured', 'reported', 'kernel'}
            or evidence['configured'] not in ('PRESENT', 'MISSING', 'UNAVAILABLE')):
        return False
    comparable = ('SAME_FILE', 'DIFFERENT_FILE') if evidence['configured'] == 'PRESENT' else ('PRESENT',)
    observed = ('MISSING', 'UNAVAILABLE') + comparable
    return evidence['reported'] in observed + ('UNSET',) and evidence['kernel'] in observed
