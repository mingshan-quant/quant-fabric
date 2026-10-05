"""Offline real billing-profile producer/consumer; never financial admission.

Source trust is an independently pinned release index, not the profile's own
integers/signature. No downloads, SDK, HTTP, provider or finance calls here.
Uses the public deepseek-recipe API to render AND tokenize the whole request.
"""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import importlib
import importlib.util
from importlib.machinery import EXTENSION_SUFFIXES
import json
from pathlib import Path
import sys

R1_SHA = '3078aa607880bd8c19c5eec2ae86109895b31e9925be584096f4c1ec018fb5a9'
RECIPE_COMMIT = '8cadfede7063c896b944e7bae05daa3549ae97ea'
INIT_SHA = 'e52ab6b2dff1f2e33ef24ce346191b9a046de5c25b08a8c0f873293fe640cd5d'
MODEL = 'deepseek-flash'
VERSION = 'DeepSeek-V4.1-Flash'
HF = 'https://huggingface.co/deepseek-ai/' + VERSION
SPECIAL = {'BOS_TOKEN':'<｜begin▁of▁sentence｜>', 'EOS_TOKEN':'<｜end▁of▁sentence｜>',
    'SYSTEM_SP_TOKEN':'<｜System｜>', 'USER_SP_TOKEN':'<｜User｜>',
    'ASSISTANT_SP_TOKEN':'<｜Assistant｜>', 'THINKING_START_TOKEN':'<think>',
    'THINKING_END_TOKEN':'</think>'}

def need(ok, why):
    if not ok: raise ValueError('billing_profile:' + why)

def sha(raw): return hashlib.sha256(raw).hexdigest()
def encoded(obj): return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()

def raw(path,maximum):
    with Path(path).open('rb') as stream: b=stream.read(maximum+1)
    need(len(b)<=maximum,'bounded_file');return b

def obj(b):
    def unique(items):
        d={}
        for k,v in items: need(k not in d,'duplicate_json_key');d[k]=v
        return d
    v=json.loads(b.decode('utf-8'),object_pairs_hook=unique,
        parse_constant=lambda _:need(False,'nonfinite_json'))
    need(type(v) is dict,'json_object');return v

def stamp(s):
    t=datetime.fromisoformat(s.replace('Z','+00:00'));need(t.tzinfo is not None,'timezone');return t

def pin_file(root,ref,maximum):
    need(set(ref)=={'path','size_bytes','sha256'},'file_ref_shape')
    part=Path(ref['path']);need(not part.is_absolute() and '..' not in part.parts,'relative_file')
    p=(root/part).resolve(strict=True);need(p.is_relative_to(root),'file_escape')
    b=raw(p,maximum)
    need(type(ref['size_bytes']) is int and len(b)==ref['size_bytes'] and sha(b)==ref['sha256'],'file_pin')
    return p,b

def load_r1(path):
    p=Path(path).resolve(strict=True);need(sha(raw(p,65536))==R1_SHA,'r1_source_pin')
    s=importlib.util.spec_from_file_location('_pinned_cost_preparation_r1',p)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

class Release:
    """Pinned public-source qualification input, distinct from a spending grant.

    expected_sha must come from the integrator's independently fixed source
    provenance/configuration. Accepting a profile's own hash as that pin defeats
    this trust boundary. No candidate future receipt is required to construct it.
    """
    def __init__(self,index_path,expected_sha,root,now):
        b=raw(index_path,65536);need(sha(b)==expected_sha,'independent_release_index_pin')
        self.index=obj(b);self.root=Path(root).resolve(strict=True);self.sha=expected_sha
        self.check(now)
    def check(self,now):
        r=self.index
        need(r['schema']=='quant-fabric/deepseek-release-binding/1','release_schema')
        need((r['model'],r['served_version'])==(MODEL,VERSION),'release_model_version')
        need(r['recipe_source_commit']==RECIPE_COMMIT and r['recipe_version']=='0.1.0','recipe_source_version')
        need(stamp(r['not_before'])<=now<stamp(r['expires_at']),'release_window')
        need(type(r['synthetic_test_only']) is bool,'explicit_source_kind')
        if not r['synthetic_test_only']:
            revision=r['tokenizer_revision']
            need(type(revision) is str and len(revision)==40 and all(c in '0123456789abcdef' for c in revision),'tokenizer_revision')
            need(r['tokenizer_source_url']==HF+'/resolve/'+revision+'/tokenizer.json','current_model_tokenizer_provenance')
            need(r['api_model_binding_source']=='https://api-docs.deepseek.com/quick_start/pricing/','model_alias_source')
            need(r['runtime_files'][0]['sha256']==INIT_SHA,'official_package_init_pin')
        self.token_path,self.token_bytes=pin_file(self.root,r['tokenizer'],16777216)
        runtime=r['runtime_files']
        package=Path(r['package_directory'])
        need(not package.is_absolute() and '..' not in package.parts and package.name=='deepseek_recipe','package_directory')
        self.package=(self.root/package).resolve(strict=True)
        need(self.package.is_relative_to(self.root),'package_escape')
        need(type(runtime) is list and len(runtime)==2 and runtime[0]['path']==str(package/'__init__.py'),'runtime_closure')
        native=Path(runtime[1]['path'])
        need(native.parent==package and native.name.startswith('_native.'),'native_location')
        need(r['synthetic_test_only'] or any(native.name.endswith(s) for s in EXTENSION_SUFFIXES),'native_extension_required')
        self.init_path,_=pin_file(self.root,runtime[0],65536)
        self.native_path,_=pin_file(self.root,runtime[1],67108864)
    def module(self,now):
        self.check(now) # Replacement/static pins are checked BEFORE any import.
        pkg=self.package
        for name in ('deepseek_recipe','deepseek_recipe._native'):
            m=sys.modules.get(name)
            if m is not None:
                target=self.init_path if name=='deepseek_recipe' else self.native_path
                need(Path(m.__file__).resolve()==target,'already_loaded_source_mismatch')
        sys.path.insert(0,str(pkg.parent))
        try: module=importlib.import_module('deepseek_recipe')
        finally: sys.path.pop(0)
        self.check(now)
        need(Path(module.__file__).resolve()==self.init_path and
            list(map(lambda p:Path(p).resolve(),module.__path__))==[pkg],'loaded_package_origin')
        native=sys.modules.get('deepseek_recipe._native')
        need(native is not None and Path(native.__file__).resolve()==self.native_path,'loaded_native_origin')
        need(module.__version__=='0.1.0','loaded_recipe_version')
        for name in ('ChatCompletionRequest','ConversionOptions','DeepseekV41Encoding','Tokenizer'):
            need(getattr(module,name,None) is getattr(native,name,object()),'loaded_native_export')
        for name,value in SPECIAL.items():need(getattr(module,name,None)==value,'encoding_special_token_constant')
        return module

def full_request(body):
    value=obj(body)
    # Only max_tokens has the documented generated-completion bound.
    need('max_tokens' in value and 'max_completion_tokens' not in value and
         'max_output_tokens' not in value,'documented_max_tokens_only')
    allowed={'model','messages','reasoning_effort','thinking','max_tokens','n',
             'stream','stream_options','temperature','top_p','tools','tool_choice'}
    need(set(value)<=allowed,'uncovered_wire_parameter')
    need(value.get('thinking',{'type':'enabled'})=={'type':'enabled'},'thinking_mismatch')
    need(value.get('tool_choice','none')=='none' and not value.get('tools'),'no_tool_input')
    for message in value['messages']:
        need(set(message)=={'role','content'},'uncovered_message_parameter')
    return value

def measure(body,release,now):
    value=full_request(body);module=release.module(now)
    # Exact public ABI: full ChatCompletionRequest conversion, not concatenation
    # of message contents. Reasoning/system/role/special tokens belong in prompt.
    converted=module.ChatCompletionRequest(value).convert(module.ConversionOptions())
    renderer=module.DeepseekV41Encoding()
    rendered=renderer.render_conversation(converted.conversation)
    need(type(rendered.prompt) is str and len(rendered.prompt.encode())<=1048576,'rendered_prompt_bound')
    need(rendered.image_sources==[],'unexpected_media')
    token_obj=obj(release.token_bytes)
    need(token_obj.get('truncation') is None and token_obj.get('padding') is None,'tokenizer_truncation_or_padding')
    tokenizer=module.Tokenizer.from_str(release.token_bytes.decode('utf-8'))
    token_ids=renderer.with_tokenizer(tokenizer).encode(converted.conversation)
    need(type(token_ids) is list and 1<=len(token_ids)<=1048576 and
         all(type(t) is int and 0<=t<2**32 for t in token_ids),'complete_token_ids')
    # Cross-check exact rendered prompt, with add-special-tokens disabled by the
    # public Tokenizer.encode ABI. Count includes already-rendered special tokens.
    need(tokenizer.encode(rendered.prompt)==token_ids,'render_and_encode_disagree')
    for spelling in SPECIAL.values():
        ids=tokenizer.encode(spelling)
        need(type(ids) is list and len(ids)==1,'special_token_not_single_id')
    release.check(now)
    return {'prompt_tokens':len(token_ids),'rendered_prompt_identity':{'size_bytes':len(rendered.prompt.encode()),'sha256':sha(rendered.prompt.encode())},
        'token_ids_sha256':sha(encoded(token_ids)), 'tokenizer_sha256':sha(release.token_bytes),
        'release_index_sha256':release.sha,'recipe_source_commit':RECIPE_COMMIT,
        'synthetic_test_only':release.index['synthetic_test_only']}

def build_profile(C,material,body,intent,tariff_bytes,release,now):
    C.validate_intent(intent,material,now);C.validate_body(body,intent);C.validate_tariff(tariff_bytes,now)
    need(release.index['tariff_identity']=={'size_bytes':len(tariff_bytes),'sha256':sha(tariff_bytes)},
         'independently_bound_tariff_identity')
    seen=measure(body,release,now)
    profile={'schema':'quant-fabric/deepseek-billing-profile/1','model':MODEL,'served_version':VERSION,
        'final_body_identity':{'size_bytes':len(body),'sha256':sha(body)},'material_identity':intent['material_identity'],
        'intent_sha256':sha(encoded(intent)),'measurement':seen,'completion_tokens_upper':full_request(body)['max_tokens'],
        'completion_semantics_source':'https://api-docs.deepseek.com/api/create-chat-completion/',
        'completion_includes_reasoning':True,'maximum_actual_requests':1}
    profile['sha256']=sha(encoded(profile));return profile

def quote(C,material,body,intent,tariff_bytes,release,now,profile=None):
    # Profile integers alone never enter arithmetic. Recompute through the
    # independently pinned release/runtime and compare the entire supplied object.
    tariff=C.validate_tariff(tariff_bytes,now)
    age=intent['quote_constraints']['maximum_tariff_age_seconds']
    need(type(age) is int and 0<age<=86400,'explicit_tariff_age_policy')
    observed=C.instant(tariff['observed_at']);need(observed<=now<observed+timedelta(seconds=age),'tariff_observation_expired')
    expected=build_profile(C,material,body,intent,tariff_bytes,release,now)
    if profile is not None:need(encoded(profile)==encoded(expected),'billing_profile_drift')
    packet=C.prepare(material,body,intent,tariff_bytes,now)
    count=expected['measurement']['prompt_tokens'];out=expected['completion_tokens_upper']
    calculation=C.arithmetic(count,out,tariff,intent)
    synthetic=expected['measurement']['synthetic_test_only']
    need(not synthetic or (intent.get('synthetic_test_only') is True and intent['task_id'].startswith('SYNTHETIC_')),
         'synthetic_release_cannot_qualify_real_intent')
    packet.update(schema='quant-fabric/source-bound-governance-quote/2',
        status='SYNTHETIC_ABI_TEST_ONLY' if synthetic else 'SOURCE_BOUND_QUOTE_FINANCIAL_HELD',
        billing_profile=expected,billable_input_tokens_upper=count,billable_output_tokens_upper=out,
        quote_arithmetic=calculation,reliable_total_cny_ceiling=None if synthetic else calculation['rounded_cny'],
        billing_profile_verified=not synthetic,live_billing_verified=False,
        live_provider_or_sdk_observation=False,
        quote_valid_until=min(C.instant(intent['expires_at']),stamp(release.index['expires_at']),observed+timedelta(seconds=age)).isoformat(),
        applicability='PINNED_MODEL_RENDERER_TOKENIZER_AND_OBSERVED_TARIFF_WINDOW_ONLY',
        on_failure_or_timeout='KEEP_WHOLE_REQUEST_CEILING_RESERVED_COST_UNKNOWN_NO_REFUND_NO_RETRY',
        missing=['ORIGINAL_APPLICABLE_FINITE_FEE_DECISION_AND_ATOMIC_FINANCIAL_AUTHORITY'],
        claim_created=False,provider_permission=False,financial_admission='HELD',actual_cost=None,actual_cost_status='UNKNOWN')
    packet.pop('packet_sha256');packet['packet_sha256']=sha(encoded(packet));return packet

def verify_quote(C,packet,material,body,intent,tariff_bytes,release,now):
    expected=quote(C,material,body,intent,tariff_bytes,release,now,packet['billing_profile'])
    need(encoded(packet)==encoded(expected),'quote_drift')

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('r1-source','material','final-body','intent','tariff','release-index','release-index-sha','release-root','out'):
        p.add_argument('--'+name,required=True)
    a=p.parse_args(argv)
    try:
        C=load_r1(a.r1_source);now=datetime.now(timezone.utc)
        release=Release(a.release_index,a.release_index_sha,a.release_root,now)
        packet=quote(C,raw(a.material,27000),raw(a.final_body,131072),obj(raw(a.intent,262144)),raw(a.tariff,262144),release,now)
        with Path(a.out).open('xb') as f:f.write(encoded(packet)+b'\n')
        print(json.dumps({'status':packet['status'],'quote_cny':packet['reliable_total_cny_ceiling'],
            'packet_sha256':packet['packet_sha256'],'financial_admission':'HELD','provider_calls':0}))
        return 2 # Quote succeeds; this executable still never authorizes a send.
    except Exception as exc:
        print(json.dumps({'status':'HELD_PROFILE_OR_QUOTE_FAILED','error':type(exc).__name__+':'+str(exc),
            'financial_admission':'HELD','provider_calls':0}));return 2

if __name__=='__main__':raise SystemExit(main())
