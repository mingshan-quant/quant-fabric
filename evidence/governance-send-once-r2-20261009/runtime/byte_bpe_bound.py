"""A conditional mathematical byte-BPE upper bound, NOT an API/token estimate.

Caller must supply the complete rendered prompt and authenticate the tokenizer
configuration/model/API template separately. No runtime authority override.
"""
import hashlib


def need(value, reason):
    if not value:
        raise ValueError('byte_bpe_bound:' + reason)


def byte_alphabet():
    # ByteLevel bytes_char(): printable byte values retain their codepoint;
    # each remaining byte is mapped bijectively into codepoints >=256.
    visible = list(range(33, 127)) + list(range(161, 173)) + list(range(174, 256))
    mapping = {b: chr(b) for b in visible}
    next_code = 256
    for b in range(256):
        if b not in mapping:
            mapping[b] = chr(next_code); next_code += 1
    return set(mapping.values())


def validate_byte_bpe(tokenizer):
    need(isinstance(tokenizer, dict), 'configuration')
    need(tokenizer.get('normalizer') is None, 'normalization_unproved')
    need(tokenizer.get('post_processor') is None, 'postprocessor_unproved')
    need(tokenizer.get('padding') is None, 'padding_unproved')
    need(tokenizer.get('truncation') is None, 'truncation_unproved')
    pre = tokenizer.get('pre_tokenizer')
    # Narrow supported proof only: no arbitrary Sequence/Split/Metaspace which
    # might prepend/duplicate bytes. Unknown actual V4.1 shapes stay HELD.
    need(isinstance(pre, dict) and pre.get('type') == 'ByteLevel', 'pretokenizer_unproved')
    need(set(pre) <= {'type','add_prefix_space','trim_offsets','use_regex'} and
        pre.get('add_prefix_space') is False and type(pre.get('use_regex')) is bool,
        'prefix_or_unknown_bytelevel_option')
    model = tokenizer.get('model')
    need(isinstance(model, dict) and model.get('type') == 'BPE', 'not_bpe')
    need(model.get('continuing_subword_prefix') in (None, '') and
        model.get('end_of_word_suffix') in (None, '') and model.get('dropout') in (None, 0),
        'expanding_or_random_model')
    vocab = model.get('vocab')
    need(isinstance(vocab, dict) and byte_alphabet() <= vocab.keys(), 'incomplete_byte_alphabet')
    need(all(type(vocab[s]) is int and vocab[s] >= 0 for s in byte_alphabet()), 'invalid_byte_ids')
    added = tokenizer.get('added_tokens', [])
    need(isinstance(added, list) and all(isinstance(t, dict) and
        isinstance(t.get('content'), str) and bool(t['content']) for t in added), 'empty_added_token')
    # Every byte alphabet symbol exists: unknown/byte_fallback never expands a
    # mapped byte; BPE merges only reduce the count. Nonempty added tokens consume
    # at least one input byte, so replacing them by one ID cannot increase it.
    return True


def prove_rendered_bound(tokenizer, rendered_prompt):
    validate_byte_bpe(tokenizer)
    need(isinstance(rendered_prompt, str) and rendered_prompt, 'empty_rendered_prompt')
    raw = rendered_prompt.encode('utf-8', errors='strict')
    return {'schema':'byte_bpe_rendered_upper_bound_v1',
        'rendered_utf8_bytes':len(raw), 'input_token_upper_bound':len(raw),
        'rendered_sha256':hashlib.sha256(raw).hexdigest(),
        'mathematical_bound_valid_for_validated_pipeline':True,
        'model_configuration_authenticated':False,
        'api_template_applicability_verified':False,
        'provider_send_permitted':False}


def peak_fee(bound, output_tokens=8192):
    need(type(bound) is int and bound > 0 and type(output_tokens) is int and
        1 <= output_tokens <= 8192, 'integer_caps')
    # One micro-CNY is 1e-6 CNY: peak 2CNY/M input,8CNY/M output.
    amount = 2 * bound + 8 * output_tokens
    return {'maximum_micro_cny':amount, 'owner_cap_micro_cny':1600000,
        'within_cap':amount <= 1600000, 'discount_assumed':False,
        'server_cancellation_assumed':False, 'provider_send_permitted':False}


def compact_wire(raw, parse):
    """Strict one fresh system/user pair; body bytes are NOT prompt tokens.

    This produces the actual message strings for the official template renderer,
    not a fabricated input count. SDK may append system content; all of it must
    fit these final-wire limits or the invocation is rejected before sending.
    """
    need(type(raw) is bytes and len(raw) <= 32768, 'wire_byte_cap')
    body = parse(raw)
    need(isinstance(body,dict) and body.get('model')=='deepseek-flash', 'model')
    need(('tools' not in body or body['tools']==[]) and body.get('tool_choice') in (None,'none'), 'tools_not_empty')
    need(type(body.get('max_tokens')) is int and 1 <= body['max_tokens'] <= 8192 and
        'max_completion_tokens' not in body, 'explicit_official_output_cap')
    need(set(body) <= {'model','messages','tools','tool_choice','max_tokens','stream',
        'stream_options','reasoning_effort','thinking','temperature','top_p'}, 'unknown_wire_field')
    messages=body.get('messages')
    need(isinstance(messages,list) and [m.get('role') if isinstance(m,dict) else None for m in messages]
        == ['system','user'], 'fresh_two_message_contract')
    need(all(set(m)=={'role','content'} and isinstance(m['content'],str) for m in messages),
        'names_images_history_or_reasoning')
    need(sum(len(m['content'].encode('utf-8')) for m in messages) <= 16384, 'complete_message_bytes')
    need(body.get('reasoning_effort','high')=='high' and body.get('thinking',{'type':'enabled'})
        == {'type':'enabled'}, 'fixed_reasoning_profile')
    return {'messages':messages, 'max_tokens':body['max_tokens'],
        'wire_sha256':hashlib.sha256(raw).hexdigest(), 'wire_utf8_bytes':len(raw),
        'message_utf8_bytes':sum(len(m['content'].encode('utf-8')) for m in messages),
        'tools_wire_state':'EMPTY_ARRAY' if 'tools' in body else 'ABSENT_NO_TOOLS',
        'rendering_required':True, 'provider_send_permitted':False}
