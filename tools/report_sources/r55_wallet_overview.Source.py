_wallet_previous_window_readout = _account_window_readout
_wallet_previous_attach_readout = _attach_account_readout
_wallet_previous_render = _owner_scale_markdown


def _daily_wallet_overview(end, account):
    import subprocess
    from tempfile import TemporaryDirectory

    cutoff = _ri_time(end)
    deadline = cutoff + timedelta(minutes=5)
    remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
    missing = {'status': 'UNKNOWN', 'reason': 'WALLET_DAILY_WINDOW_MISSED'}
    if not 0 < remaining <= 300:
        return missing
    entry = ("import runpy, sys; bundle = sys.argv.pop(1); sys.path.insert(0, bundle); "
             "runpy.run_path(bundle + '/tools/account_wallet_source.py', run_name='__main__')")
    python = '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python'
    try:
        with TemporaryDirectory(prefix='qf-report-wallet-') as directory:
            for name, source in _daily_wallet_sources.items():
                target = Path(directory) / name
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(source)
            remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
            if remaining <= 0:
                return missing
            result = subprocess.run([python, '-I', '-B', '-c', entry, directory,
                                     account['selected_package_sha256']],
                                    capture_output=True, timeout=min(6, remaining))
        value = _ri_json(result.stdout, limit=8192)
        if result.returncode or value.get('status') != 'READ':
            return {'status': 'UNKNOWN', 'reason': 'WALLET_DAILY_READER_UNAVAILABLE'}
        pin = value['source_pin']
        if (value['schema'] != 'qf.report-wallet-observation.v1'
                or value['coverage'] != 'VENUE_RETURNED_WALLETS'
                or value['requested_quote_asset'] != 'USDT'
                or value['binding_record_sha256'] != account['binding_sha256']
                or value['run_id'] != account['run_id']
                or value['selected_package_sha256'] != account['selected_package_sha256']
                or pin['endpoint'] != '/sapi/v1/asset/wallet/balance'):
            return {'status': 'UNKNOWN', 'reason': 'WALLET_DAILY_SOURCE_BINDING_CHANGED'}
        return value if cutoff <= _ri_time(pin['received_at']) < deadline else missing
    except subprocess.TimeoutExpired:
        return {'status': 'UNKNOWN', 'reason': 'WALLET_DAILY_TIMEOUT'}
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return {'status': 'UNKNOWN', 'reason': 'WALLET_DAILY_READER_UNAVAILABLE'}


def _account_window_readout(root, window, observed):
    account = _wallet_previous_window_readout(root, window, observed)
    if account.get('status') != 'READ' or not account.get('binding_sha256'):
        return account
    return dict(account, wallet_overview=_daily_wallet_overview(window['end'], account))


def _attach_account_readout(view, readout):
    if 'wallet_overview' not in readout:
        return _wallet_previous_attach_readout(view, readout)
    current = view['current_mini_hub_v1']
    prospective = dict(view, current_mini_hub_v1=dict(current, owner_account_v1=readout))
    prospective.pop('projection_sha256', None)
    if len(_ri_dump(prospective)) > 1_999_900:
        readout = {key: value for key, value in readout.items() if key != 'wallet_overview'}
    _wallet_previous_attach_readout(view, readout)


def _owner_scale_markdown(report, current, view, test_draft):
    text = _wallet_previous_render(report, current, view, test_draft)
    overview = current.get('owner_account_v1', {}).get('wallet_overview')
    if overview is None:
        return text
    if overview['status'] == 'READ':
        total = overview['reported_wallet_rows_sum']
        sampled = overview['source_pin']['received_at']
        line = f'G1钱包｜已返回钱包合计 {total} USDT @ {sampled}；整户净收益缺可比估值及外部流水。\n'
    else:
        line = f"G1钱包｜总览缺证 {overview['reason']}。\n"
    if len(text) + len(line) > 4000:
        return text
    lines = text.splitlines(keepends=True)
    lines.insert(3 if test_draft else 2, line)
    return ''.join(lines)
