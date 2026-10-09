import json,math
def check(ok,why):
    if not ok: raise RuntimeError("peak_once:"+why)

def strict(raw):
    def pairs(items):
        result={}
        for k,v in items:
            check(k not in result,'duplicate_key');result[k]=v
        return result
    def invalid(value):raise ValueError('peak_once:nonfinite')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)

def wire(raw,expected_user):
    check(type(raw) is bytes and len(raw)<=131072,'wire_bound')
    body=strict(raw)
    allowed={'model','messages','tools','tool_choice','max_tokens','stream','stream_options',
             'reasoning_effort','thinking','temperature','top_p','n','response_format'}
    check(isinstance(body,dict) and set(body)<=allowed and body.get('model')=='deepseek-flash','wire_model_fields')
    check(body.get('tools') in (None,[]) and body.get('tool_choice') in (None,'none'),'tools')
    check(type(body.get('max_tokens')) is int and 1<=body['max_tokens']<=8192,'output_cap')
    messages=body.get('messages')
    check(isinstance(messages,list) and len(messages)==2 and
        [m.get('role') if isinstance(m,dict) else None for m in messages]==['system','user'] and
        all(set(m)=={'role','content'} and type(m['content']) is str for m in messages),'fresh_text_messages')
    check(messages[1]['content']==expected_user,'exact_primary_not_auxiliary')
    check(type(body.get('n',1)) is int and body.get('n',1)==1,'one_output')
    check(body.get('reasoning_effort','high')=='high' and body.get('thinking',{'type':'enabled'})=={'type':'enabled'},'reasoning_profile')
    check(type(body.get('stream',False)) is bool,'stream_type')
    check('stream_options' not in body or body['stream'] is True and body['stream_options']=={'include_usage':True},'stream_options')
    for name,lo,hi in [('temperature',0,2),('top_p',0,1)]:
        if name in body:check(type(body[name]) in (int,float) and math.isfinite(body[name]) and lo<=body[name]<=hi,'sampling')
    check(body.get('response_format',{'type':'text'}) in ({'type':'text'},{'type':'json_object'}),'response_format')
    return body
