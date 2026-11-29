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


def _wallet_opening(root, cutoff):
    """Read the preceding report's sealed account and wallet observation."""
    from operating_report import directory, read_ready

    ready = read_ready(directory(root, cutoff), cutoff)
    if ready is None:
        raise ValueError('WALLET_COMPARISON_PRIOR_SEAL_MISSING')
    report, _, pointer = ready
    view = report['research_operating_v1']
    account = view['current_mini_hub_v1']['owner_account_v1']
    projection = view['projection_sha256']
    body = {key: value for key, value in view.items() if key != 'projection_sha256'}
    if (_ri_time(view['window']['end']) != cutoff
            or any(_ri_time(view['window'][key]) != _ri_time(report['window'][key]) for key in ('start', 'end'))
            or hashlib.sha256(_ri_dump(body)).hexdigest() != projection
            or _ri_time(account['cashflow']['end_exclusive']) != cutoff):
        raise ValueError('WALLET_COMPARISON_PRIOR_SEAL_MISMATCH')
    seal = dict(report_id=report['report_id'], revision=report['revision'],
                report_sha256=pointer['json']['sha256'], projection_sha256=projection)
    return account, seal


def _wallet_sample(account, wallet, cutoff):
    from decimal import Decimal, InvalidOperation, localcontext

    if (account['status'] != 'READ' or account['schema'] != 'qf.report-account-source.v1'
            or wallet.get('status') != 'READ' or wallet['schema'] != 'qf.report-wallet-observation.v1'
            or wallet['coverage'] != 'VENUE_RETURNED_WALLETS'
            or wallet['valuation'] != 'VENUE_REPORTED_WALLET_BALANCE'
            or wallet['requested_quote_asset'] != 'USDT'
            or wallet['binding_record_sha256'] != account['binding_sha256']
            or not all(wallet[key] == account[key] for key in ('run_id', 'selected_package_sha256'))):
        raise ValueError('WALLET_COMPARISON_SAMPLE_SCOPE_UNPROVEN')
    pin = wallet['source_pin']
    observed = _ri_time(pin['received_at'])
    if (pin['endpoint'] != '/sapi/v1/asset/wallet/balance'
            or type(pin['bytes']) is not int or pin['bytes'] <= 0
            or not re.fullmatch('[0-9a-f]{64}', pin['sha256'])
            or not cutoff <= observed < cutoff + timedelta(minutes=5)):
        raise ValueError('WALLET_COMPARISON_SOURCE_WINDOW')

    def amount(value):
        if type(value) is not str:
            raise ValueError('WALLET_COMPARISON_AMOUNT')
        try:
            number = Decimal(value)
        except InvalidOperation:
            raise ValueError('WALLET_COMPARISON_AMOUNT') from None
        if not number.is_finite() or abs(number) >= Decimal('1e20') or number.as_tuple().exponent < -18:
            raise ValueError('WALLET_COMPARISON_AMOUNT')
        return number

    scope = {}
    with localcontext() as context:
        context.prec = 64
        total = Decimal(0)
        for name, row in wallet['wallets'].items():
            if not name or name != name.strip() or not name.isprintable() or type(row['active']) is not bool:
                raise ValueError('WALLET_COMPARISON_ROW_SCOPE')
            scope[name] = row['active']
            total += amount(row['balance'])
        if (not scope or len({name.casefold() for name in scope}) != len(scope)
                or total != amount(wallet['reported_wallet_rows_sum'])):
            raise ValueError('WALLET_COMPARISON_TOTAL_MISMATCH')
    return scope, total


def _compare_wallet_observations(root, window, closing_account, closing_wallet):
    from decimal import localcontext

    try:
        start, end = (_ri_time(window[key]) for key in ('start', 'end'))
        if end - start != timedelta(days=1):
            raise ValueError('WALLET_COMPARISON_NONDAILY_WINDOW')
        if _ri_time(closing_account['cashflow']['end_exclusive']) != end:
            raise ValueError('WALLET_COMPARISON_CLOSING_WINDOW_MISMATCH')
        opening_account, seal = _wallet_opening(root, start)
        opening_wallet = opening_account.get('wallet_overview')
        if not opening_wallet:
            raise ValueError('WALLET_COMPARISON_PRIOR_OVERVIEW_MISSING')
        opening_scope, opening_total = _wallet_sample(opening_account, opening_wallet, start)
        closing_scope, closing_total = _wallet_sample(closing_account, closing_wallet, end)
        if (opening_scope != closing_scope
                or opening_wallet['reader_module_sha256'] != closing_wallet['reader_module_sha256']):
            raise ValueError('WALLET_COMPARISON_RETURNED_SCOPE_CHANGED')
        account_label = opening_account['account_scope_label_sha256']
        if (not re.fullmatch('[0-9a-f]{64}', account_label)
                or account_label != closing_account['account_scope_label_sha256']):
            raise ValueError('WALLET_COMPARISON_ACCOUNT_CHANGED')
        binding_fields = ('run_id', 'selected_package_sha256', 'binding_sha256')
        same_binding = (re.fullmatch('[0-9a-f]{64}', opening_account['binding_sha256'])
                        and all(opening_account[key] == closing_account[key] for key in binding_fields))
        # The existing account comparison checked the prior run's credentials
        # under Root. Reuse only its identity proof for this very same seal.
        scope_proof = closing_account.get('sample_comparison', {})
        same_account_proved = (scope_proof.get('status') == 'READ' and scope_proof.get('prior_seal') == seal
                               and scope_proof.get('scope') == 'BETWEEN_ACCOUNT_OBSERVATIONS_WITH_MARK_TO_MARKET')
        if not (same_binding or same_account_proved):
            raise ValueError('WALLET_COMPARISON_ACCOUNT_BINDING_UNPROVEN')
        with localcontext() as context:
            context.prec = 64
            change = format(closing_total - opening_total, 'f')
        return dict(status='READ', scope='BETWEEN_RECEIVED_WALLET_OVERVIEWS',
                    opening_source_pin=opening_wallet['source_pin'],
                    closing_source_pin=closing_wallet['source_pin'],
                    opening_total_usdt=format(opening_total, 'f'), closing_total_usdt=format(closing_total, 'f'),
                    reported_balance_change_usdt=change, wallet_count=len(opening_scope), prior_seal=seal,
                    whole_account_net='UNKNOWN_EXTERNAL_FLOW_COVERAGE')
    except (ImportError, OSError, KeyError, TypeError, ValueError, AttributeError) as error:
        reason = str(error)
        return {'status': 'UNKNOWN', 'reason': reason if reason.startswith('WALLET_COMPARISON_')
                else 'WALLET_COMPARISON_SOURCE_UNAVAILABLE'}


def _account_window_readout(root, window, observed):
    account = _wallet_previous_window_readout(root, window, observed)
    if account.get('status') != 'READ' or not account.get('binding_sha256'):
        return account
    wallet = _daily_wallet_overview(window['end'], account)
    if wallet.get('status') == 'READ' and 'start' in window:
        wallet = dict(wallet, balance_comparison=_compare_wallet_observations(root, window, account, wallet))
    return dict(account, wallet_overview=wallet)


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
        comparison = overview.get('balance_comparison', {})
        if comparison.get('status') == 'READ':
            change = comparison['reported_balance_change_usdt']
            line = (f'G1钱包｜已返回钱包合计 {total} USDT @ {sampled}；'
                    f'两次采样总览差 {change} USDT；整户净收益缺外部资金流证据。\n')
        else:
            line = f'G1钱包｜已返回钱包合计 {total} USDT @ {sampled}；整户净收益缺可比估值及外部流水。\n'
    else:
        line = f"G1钱包｜总览缺证 {overview['reason']}。\n"
    if len(text) + len(line) > 4000:
        return text
    lines = text.splitlines(keepends=True)
    lines.insert(3 if test_draft else 2, line)
    return ''.join(lines)
