"""One bounded metadata GET; no inference, retries or credential output."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import dotenv_values


def main():
    values = dotenv_values('/opt/quant-fabric/09_configs/hermes/.env')
    key = values.get('DEEPSEEK_API_KEY') or os.environ.get('DEEPSEEK_API_KEY')
    if not key:
        raise SystemExit('KEY_MISSING_NO_REQUEST')
    result = {'observed_utc': datetime.now(timezone.utc).isoformat(),
              'endpoint': 'https://api.deepseek.com/models', 'method': 'GET',
              'inference_calls': 0, 'metadata_requests': 1, 'automatic_retries': 0,
              'configuration_changed': False, 'credentials_logged': False,
              'source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    try:
        with httpx.Client(timeout=15, follow_redirects=False, trust_env=False,
                          transport=httpx.HTTPTransport(retries=0)) as client:
            with client.stream('GET', result['endpoint'],
                               headers={'Authorization': 'Bearer ' + key}) as response:
                result['status_code'] = response.status_code
                result['server_date'] = response.headers.get('date')
                raw = bytearray()
                for chunk in response.iter_bytes():
                    if len(raw) + len(chunk) > 65536:
                        raise ValueError('metadata_response_too_large')
                    raw.extend(chunk)
                result['response_bytes'] = len(raw)
                result['response_sha256'] = hashlib.sha256(raw).hexdigest()
                if response.status_code == 200:
                    body = json.loads(raw)
                    assert body.get('object') == 'list' and isinstance(body.get('data'), list)
                    assert len(body['data']) <= 64
                    allowed = ('id', 'object', 'owned_by', 'name', 'context_window',
                               'max_output_tokens', 'input_modalities', 'output_modalities',
                               'effort', 'api_capabilities')
                    result['models'] = [{k: row[k] for k in allowed if k in row}
                                        for row in body['data'] if isinstance(row, dict)]
                    result['scope'] = 'ACCOUNT_METADATA_ONLY_NOT_GOVERNANCE_OR_FEE_QUALIFICATION'
    except Exception as exc:
        result['error_type'] = type(exc).__name__
        result['scope'] = 'FAILED_NO_RETRY_NO_INFERENCE'
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
