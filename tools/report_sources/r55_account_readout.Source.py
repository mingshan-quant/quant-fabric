def _previous_account_anchor(root, start):
    """Read only the immediately preceding verified seal from the existing spool."""
    try:
        from operating_report import directory, read_ready
        cutoff = _ri_time(start)
        ready = read_ready(directory(root, cutoff), cutoff)
        if ready is None:
            return None
        report, _, pointer = ready
        view = report['research_operating_v1']
        account = view['current_mini_hub_v1']['owner_account_v1']
        sample = account['sample']
        expected = view['projection_sha256']
        body = {k: v for k, v in view.items() if k != 'projection_sha256'}
        if (_ri_time(view['window']['end']) != cutoff
                or any(_ri_time(view['window'][k]) != _ri_time(report['window'][k]) for k in ('start', 'end'))
                or hashlib.sha256(_ri_dump(body)).hexdigest() != expected
                or account['status'] != 'READ' or account['schema'] != 'qf.report-account-source.v1'
                or _ri_time(account['cashflow']['end_exclusive']) != cutoff
                or sample['status'] != 'READ'):
            return None
        return {
            'seal': {'report_id': report['report_id'], 'revision': report['revision'],
                     'report_sha256': pointer['json']['sha256'], 'projection_sha256': expected},
            'sample': {k: sample[k] for k in ('status', 'at', 'equity', 'venue_clock') if k in sample},
            'source_pins': [{k: pin[k] for k in ('endpoint', 'received_at')}
                            for pin in account['source_pins']],
            **{k: account[k] for k in ('run_id', 'selected_package_sha256', 'account_scope_label_sha256')},
        }
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _account_sample_comparison(root, start, python, readout):
    import subprocess

    try:
        opening = _previous_account_anchor(root, start)
        if opening is None or readout['sample']['status'] != 'READ':
            return {'status': 'UNKNOWN', 'reason': 'ACCOUNT_REPORT_MISSING_SAMPLE_PAIR'}
        if not readout['sample'].get('venue_clock') or not opening['sample'].get('venue_clock'):
            return {'status': 'UNKNOWN', 'reason': 'ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN'}
        payload = _ri_dump({'readout': readout, 'anchor': opening})
        if len(payload) > 620_000:
            return {'status': 'UNKNOWN', 'reason': 'ACCOUNT_REPORT_COMPARISON_INPUT_BOUND'}
        argv = [str(python), '-I', '-B', '-c', _account_report_source, '--compare-samples']
        result = subprocess.run(argv, input=payload, capture_output=True, timeout=5, check=True)
        comparison = _ri_json(result.stdout, limit=600_000)
        if comparison.get('status') not in ('READ', 'UNKNOWN'):
            raise ValueError('ACCOUNT_REPORT_SAMPLE_COMPARISON_STATUS')
        return comparison
    except subprocess.TimeoutExpired:
        return {'status': 'UNKNOWN', 'reason': 'ACCOUNT_REPORT_SAMPLE_COMPARISON_TIMEOUT'}
    except Exception as error:
        return {'status': 'UNKNOWN', 'reason': type(error).__name__}


def _account_window_readout(root, window, observed):
    import subprocess

    if root != Path('/opt/quant-fabric'):
        return {'status': 'UNKNOWN', 'reason': 'ACCOUNT_PRODUCTION_SOURCE_NOT_SELECTED'}
    end = _ri_time(window['end'])
    if not 0 <= (observed - end).total_seconds() < 300:
        return {'status': 'UNKNOWN', 'reason': 'ACCOUNT_SAMPLE_MISSED_NATURAL_WINDOW'}
    try:
        selection = root/'09_configs/research_executor_v1/native_live_runtime.json'
        state, _ = _current_document(selection, 16384)
        digest = state['selected_package_sha256']
        if type(digest) is not str or re.fullmatch('[0-9a-f]{64}', digest) is None:
            raise ValueError('ACCOUNT_REPORT_SELECTION')
        python = root/'06_services/cloud-hub-api/venv/bin/python'
        argv = [str(python), '-I', '-B', '-c', _account_report_source,
                window['start'], window['end'], digest]
        # Preserve the original 25s budget plus two independently bounded
        # public venue-clock requests. The optional tail has its own process.
        result = subprocess.run(argv, capture_output=True, timeout=29, check=True)
        readout = _ri_json(result.stdout, limit=600_000)
        if readout.get('status') == 'READ':
            if (readout.get('schema') != 'qf.report-account-source.v1'
                    or readout.get('selected_package_sha256') != digest
                    or readout['cashflow']['start'] != window['start']
                    or readout['cashflow']['end_exclusive'] != window['end']):
                raise ValueError('ACCOUNT_REPORT_RESULT_SCOPE')
            sample = readout['sample']
            if sample.get('status') == 'READ':
                if not 0 <= (_ri_time(sample['at']) - end).total_seconds() < 300:
                    readout['sample'] = {'status': 'UNKNOWN', 'reason': 'ACCOUNT_SAMPLE_OUTSIDE_WINDOW'}
                    readout['sample_comparison'] = {'status': 'UNKNOWN', 'reason': 'ACCOUNT_SAMPLE_OUTSIDE_WINDOW'}
                else:
                    readout['sample_comparison'] = _account_sample_comparison(root, window['start'], python, readout)
            elif sample.get('status') != 'UNKNOWN':
                raise ValueError('ACCOUNT_REPORT_SAMPLE_STATUS')
            else:
                readout['sample_comparison'] = {'status': 'UNKNOWN', 'reason': 'ACCOUNT_REPORT_MISSING_SAMPLE_PAIR'}
            return readout
        reason = readout.get('reason', 'ACCOUNT_SOURCE_UNAVAILABLE')
    except subprocess.TimeoutExpired:
        reason = 'ACCOUNT_SOURCE_TIMEOUT'
    except (subprocess.SubprocessError, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        reason = type(exc).__name__
    return {'status': 'UNKNOWN', 'reason': reason}


_account_previous_collect = collect_research_operating_v1


def _attach_account_readout(view, readout):
    current = view['current_mini_hub_v1']
    view.pop('projection_sha256', None)
    current['owner_account_v1'] = readout
    # Leave room for the projection's own digest within the original bound.
    if len(_ri_dump(view)) > 1_999_900:
        comparison = readout.get('sample_comparison')
        if isinstance(comparison, dict) and comparison.get('status') == 'READ':
            current['owner_account_v1'] = dict(
                readout, sample_comparison={'status': 'UNKNOWN', 'reason': 'ACCOUNT_REPORT_COMPARISON_VIEW_BOUND'})
        if len(_ri_dump(view)) > 1_999_900:
            current['owner_account_v1'] = {'status': 'UNKNOWN', 'reason': 'ACCOUNT_REPORT_VIEW_BOUND'}
            if len(_ri_dump(view)) > 1_999_900:
                current.pop('owner_account_v1')
    view['projection_sha256'] = hashlib.sha256(_ri_dump(view)).hexdigest()


def collect_research_operating_v1(root, **kwargs):
    view = _account_previous_collect(root, **kwargs)
    _attach_account_readout(view, _account_window_readout(Path(root).resolve(), view['window'],
                                                         _ri_time(view['observed_at'])))
    return view


def preserve_sealed_account_readout(snapshot, previous):
    """Carry the prior exact-window sample into an otherwise valid revision."""
    try:
        view = snapshot['research_operating_v1']
        prior = previous['research_operating_v1']
        account = prior['current_mini_hub_v1']['owner_account_v1']
        cash = account['cashflow']
        sample = account['sample']
        current = view['current_mini_hub_v1']
        watermarks = snapshot['source_watermarks']
        seal_source = {'status': 'CARRIED_FROM_VERIFIED_SEAL', 'report_id': previous['report_id'],
                       'revision': previous['revision'], 'source_identity': previous['source_identity'],
                       'projection_sha256': prior['projection_sha256'], 'account_sha256': digest(account)}
        if (account.get('schema') != 'qf.report-account-source.v1'
                or account.get('status') != 'READ' or prior['window'] != view['window']
                or cash['start'] != view['window']['start'] or cash['end_exclusive'] != view['window']['end']
                or sample.get('status') not in ('READ', 'UNKNOWN')
                or (sample['status'] == 'READ' and not
                    0 <= (_ri_time(sample['at']) - _ri_time(view['window']['end'])).total_seconds() < 300)):
            return
        body = {k: v for k, v in prior.items() if k != 'projection_sha256'}
        if hashlib.sha256(_ri_dump(body)).hexdigest() != prior.get('projection_sha256'):
            return
    except (KeyError, TypeError, ValueError, AttributeError):
        return
    # collect_snapshot shares this dict with current_state and freezes the
    # latter's watermark before the generator carries closed-window evidence.
    view['current_mini_hub_v1'] = dict(current)
    _attach_account_readout(view, account)
    carried = view['current_mini_hub_v1'].get('owner_account_v1', {})
    if carried.get('status') == 'READ':
        if carried is not account:
            seal_source['carried_account_sha256'] = digest(carried)
        watermarks['sealed_account_readout'] = seal_source
        snapshot['source_identity'] = digest(watermarks)


_account_previous_render = _owner_scale_markdown


def _owner_scale_markdown(report, current, view, test_draft):
    def safe(value):
        return str(value).replace('\n', ' ').replace('\r', ' ')[:100]

    text = _account_previous_render(report, current, view, test_draft)
    account = current.get('owner_account_v1')
    if account is None:
        return text
    line = 'G1账户｜'+safe(account.get('reason', '缺可比期初权益'))+'。'
    if account.get('status') == 'READ':
        cash, sample = account['cashflow'], account['sample']
        foreign = ('另有非USDT交易入账，完整净额待折算；分币明细见原JSON。'
                   if cash.get('non_usdt_trade_groups') else '')
        equity = ('权益采样 '+safe(sample['equity'])+' USDT @ '+safe(sample['at'])
                  if sample['status'] == 'READ' else '权益缺源 '+safe(sample['reason']))
        comparison = account.get('sample_comparison')
        if comparison is None:
            # Keep the renderer for already sealed reports byte-compatible.
            change = '权益净变动缺同账户、同窗期初样本。'
        elif comparison['status'] == 'READ':
            change = ('自 '+safe(comparison['start'])+' 至 '+safe(comparison['end'])+
                      ' 两次采样扣除划转后权益变动 '+
                      safe(comparison['equity_change_excluding_transfer_usdt'])+' USDT（含盯市）。')
        else:
            change = '采样间权益变动缺证 '+safe(comparison['reason'])+'。'
        line = ('G1账户｜同封口窗USDT成交盈亏、手续费及资金费小计 '+safe(cash['usdt_realized_trade_cashflow'])+
                ' USDT；USDT划转小计 '+safe(cash['usdt_transfer'])+' USDT；'+equity+
                '。'+foreign+change+'来源：币安USD-M income/account，原封口JSON。')
    # Match the pinned native sender's whole-message guard. The sealed
    # account data survives in JSON when there is no room in the QQ text.
    if len(text) + len(line) + 1 > 4000:
        line = 'G1账户明细见封口JSON。'
    if len(text) + len(line) + 1 > 4000:
        return text
    lines = text.splitlines(keepends=True)
    lines.insert(2 if test_draft else 1, line+'\n')
    return ''.join(lines)
