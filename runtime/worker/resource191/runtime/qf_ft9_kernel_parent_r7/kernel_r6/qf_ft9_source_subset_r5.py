"""Loaded original migration/entrypoint subset; never a full engine certificate.

Reading/compiling source does not import or execute the vendor application.
The loaded checker has no caller-provided module/function or hash alternatives.
It checks the actual sys.modules objects, original descriptor bodies, captured
builtins, defaults, globals and selected direct callee pointers.
"""
import ast
import builtins
import enum
import hashlib
import os
from pathlib import Path
import re
import stat
import sys
import types

PINS = {
 'exchange/common.py':(6572,'c585d00f57cad4f6409a4326d32fb975dd96cc5dc84039c97603d85e7308749d'),
 'exchange/__init__.py':(1765,'cb0b7e5881034ced5bd53446d795a24bb855fcff833d6f793ce1174b9126967f'),
 'enums/marginmode.py':(244,'c2cb635a4e4dba5956fe56915d7e1b201dc6bcf2ccb82ffd1e75e6172e9d3616'),
 'exchange/exchange.py':(185300, 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb'),
 'exchange/binance.py':(22894, '22e7176a1edaae626fa818c9d295a0e01eaa10cc7f35f7c7a33e6c420f6907ea'),
 'exchange/exchange_utils_timeframe.py':(3250, 'eff0ba69f833dabe101d4fa31f78a6709ab58a3dcedddc8c7e8cdffed4281dc6'),
 'resolvers/exchange_resolver.py':(3885, '69b4f26f8174778bc34b038505de30e4ee53227c8ebee7a00e4a200fd987b64a'),
 'resolvers/strategy_resolver.py':(13694, '394d55c6c1ce8f07bee80aac068deb560cf57897540b644d06000f7e68f94fe3'),
 'data/dataprovider.py':(26913, '3222d862fea2ca9dd566063b83845f99c421ba4f5eb20773ba5e64be68b0ba0e'),
 'plugins/pairlistmanager.py':(9972, 'd046acf397867160b778e2594b950ae99432e317986f9de50e6f5c3e58397d7a'),
 'optimize/backtesting.py':(82552,'1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1'),
 'util/migrations/__init__.py':(719,'a705312186256b44d3ea55d2ce294a0216830bafe2a9c6104e7a9006df9d678c'),
 'util/migrations/funding_rate_mig.py':(772,'699c33d3ae9273aa2dc120f24f621847eac007887b6e2504afa2a23045949e1d'),
 'data/history/datahandlers/idatahandler.py':(24979,'8459a25bef0c6dd1111d2b993f0b307ddadf67b65bdcaf070e96fe88ff9c3ad2'),
 'data/history/datahandlers/jsondatahandler.py':(6552,'e33020f61b55a9784b8cba18e5772b3c03a65234dc0c6c502c47e4db657353d6'),
 'configuration/config_validation.py':(17427,'7090f2529e39530a448f3430511bd3f99cb3b7eb4ac251d5da1cf12a2ad47580'),
 'enums/candletype.py':(774,'d5ed5eb91839ced73d8c39cb38b671bee02a95103ea88c267298aa8257b47d57'),
 'enums/tradingmode.py':(222,'c04f2506f12120db2919748388f47611bd98ef09fae7a16db1553745ec264a0f'),
}

def need(ok, code):
 if not ok: raise ValueError('FT9_source_subset_r5:'+code)

def shape(s):
 return (s.st_dev,s.st_ino,s.st_mode,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)

def read_sources(package_root):
 root=Path(package_root)
 need(root.is_absolute() and root.resolve(strict=True)==root,'physical_package_root')
 found={}
 for rel,(size,digest) in PINS.items():
  path=root/rel
  for part in (path,*path.parents):
   s=part.lstat()
   need(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'source_reparse')
  before=path.lstat()
  need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size==size,'source_shape')
  fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
  with os.fdopen(fd,'rb') as stream:
   need(shape(os.fstat(stream.fileno()))==shape(before),'source_open_changed')
   raw=stream.read(size+1)
   need(shape(os.fstat(stream.fileno()))==shape(before),'source_read_changed')
  need(shape(path.lstat())==shape(before) and len(raw)==size and hashlib.sha256(raw).hexdigest()==digest,'source_identity')
  found[rel]={'path':path,'raw':raw,'tree':ast.parse(raw),'code':compile(raw,str(path),'exec',dont_inherit=True,optimize=sys.flags.optimize),'shape':shape(before)}
 return found

def leverage_source(package_root):
 """Fixed original static tiers asset; no sampled substitute or network read."""
 path=Path(package_root)/'exchange/binance_leverage_tiers.json'
 for part in (path,*path.parents):
  s=part.lstat();need(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'tiers_reparse')
 before=path.lstat();need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size==3033030,'tiers_shape')
 digest=hashlib.sha256()
 with path.open('rb') as stream:
  need(shape(os.fstat(stream.fileno()))==shape(before),'tiers_open_changed')
  for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
  need(shape(os.fstat(stream.fileno()))==shape(before),'tiers_read_changed')
 need(shape(path.lstat())==shape(before) and digest.hexdigest()=='062a97a5cd1d01053e6da9e221ed1699e86c5d637cbb917886e64bc10b9e9977','tiers_identity')
 return shape(before)

def member(source, names):
 tree=source['tree']; code=source['code']
 for name in names:
  nodes=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name==name]
  codes=[c for c in code.co_consts if type(c) is types.CodeType and c.co_name==name]
  need(len(nodes)==len(codes)==1,'declared_member')
  tree,code=nodes[0],codes[0]
 return tree,code

def plain_default(node):
 try: return ast.literal_eval(node)
 except (ValueError,TypeError): raise ValueError('FT9_source_subset_r5:nonliteral_default') from None

def same_literal(a,b):
 if type(a) is not type(b):return False
 if type(a) in (list,tuple):return len(a)==len(b) and all(same_literal(x,y) for x,y in zip(a,b))
 if type(a) is dict:return set(a)==set(b) and all(same_literal(a[k],b[k]) for k in a)
 return a==b

def function(source, names, owner, module):
 node,expected=member(source,names)
 value=vars(owner).get(names[-1]); decorators=[]
 for decorator in node.decorator_list:
  need(type(decorator) is ast.Name and decorator.id in ('staticmethod','classmethod'),'unsupported_decorator')
  decorators.append(decorator.id)
 need(len(decorators)<=1,'decorator_count')
 if decorators:
  descriptor=staticmethod if decorators==['staticmethod'] else classmethod
  need(type(value) is descriptor,'original_descriptor')
  value=value.__func__
 else: need(type(value) is types.FunctionType,'ordinary_function_descriptor')
 defaults=tuple(plain_default(n) for n in node.args.defaults) or None
 kw={arg.arg:plain_default(default) for arg,default in zip(node.args.kwonlyargs,node.args.kw_defaults) if default is not None} or None
 need(type(value) is types.FunctionType and value.__code__==expected and
      value.__globals__ is vars(module) and value.__builtins__ is vars(builtins) and
      value.__closure__ is None and not hasattr(value,'__wrapped__') and
      same_literal(value.__defaults__,defaults) and same_literal(value.__kwdefaults__,kw),
      'loaded_function_binding')
 return value

def original_module(source, name):
 module=sys.modules.get(name)
 need(type(module) is types.ModuleType and vars(module).get('__name__')==name and
      vars(module).get('__file__')==str(source['path']) and
      getattr(vars(module).get('__spec__'),'origin',None)==str(source['path']),
      'actual_loaded_module')
 return module

def original_enum(source, name, module):
 klass=vars(module).get(name)
 need(type(klass) is enum.EnumType and klass.__bases__==(enum.StrEnum,) and
      klass.__module__==module.__name__,'original_enum_class')
 node,_=member(source,[name]); expected={}
 for child in node.body:
  if type(child) is ast.Assign and len(child.targets)==1 and type(child.targets[0]) is ast.Name:
   expected[child.targets[0].id]=plain_default(child.value)
 need(set(klass.__members__)==set(expected) and all(type(v.value) is str and v.value==expected[k] for k,v in klass.__members__.items()),'original_enum_members')
 for child in node.body:
  if type(child) is ast.FunctionDef:function(source,[name,child.name],klass,module)
 return klass

def loaded_subset(package_root):
 sources=read_sources(package_root)
 names={rel:'freqtrade.'+(rel[:-3].replace('/','.').removesuffix('.__init__')) for rel in sources}
 modules={rel:original_module(source,names[rel]) for rel,source in sources.items()}
 ct=original_enum(sources['enums/candletype.py'],'CandleType',modules['enums/candletype.py'])
 tm=original_enum(sources['enums/tradingmode.py'],'TradingMode',modules['enums/tradingmode.py'])
 mm=original_enum(sources['enums/marginmode.py'],'MarginMode',modules['enums/marginmode.py'])
 common=modules['exchange/common.py'];exports=modules['exchange/__init__.py']
 node=next(n for n in sources['exchange/common.py']['tree'].body if type(n) is ast.Assign and any(type(t) is ast.Name and t.id=='MAP_EXCHANGE_CHILDCLASS' for t in n.targets))
 mapping=plain_default(node.value)
 resolver=modules['resolvers/exchange_resolver.py'];bc=modules['exchange/binance.py'];binance=vars(bc).get('Binance');usdm=vars(bc).get('Binanceusdm')
 need(type(vars(common).get('MAP_EXCHANGE_CHILDCLASS')) is dict and same_literal(vars(common)['MAP_EXCHANGE_CHILDCLASS'],mapping) and
      vars(exports).get('MAP_EXCHANGE_CHILDCLASS') is vars(common)['MAP_EXCHANGE_CHILDCLASS'] and vars(resolver).get('MAP_EXCHANGE_CHILDCLASS') is vars(common)['MAP_EXCHANGE_CHILDCLASS'] and
      vars(resolver).get('exchanges') is exports and vars(exports).get('Binanceusdm') is usdm,'original_exchange_resolution_graph')
 need(type(usdm) is type and usdm.__bases__==(binance,) and usdm.__module__==bc.__name__ and vars(bc).get('TradingMode') is tm and vars(bc).get('MarginMode') is mm and
      vars(usdm).get('_supported_trading_mode_margin_pairs')==[(tm.FUTURES,mm.CROSS),(tm.FUTURES,mm.ISOLATED)] and
      not any(type(v) in (types.FunctionType,staticmethod,classmethod,property) for v in vars(usdm).values()),'original_Binanceusdm_subclass')
 migrations=modules['util/migrations/__init__.py']; funding=modules['util/migrations/funding_rate_mig.py']
 migrate=function(sources['util/migrations/__init__.py'],['migrate_data'],migrations,migrations)
 fund=function(sources['util/migrations/funding_rate_mig.py'],['migrate_funding_fee_timeframe'],funding,funding)
 need(vars(migrations).get('migrate_funding_fee_timeframe') is fund and vars(funding).get('TradingMode') is tm,'migration_callee_identity')
 data=modules['data/history/datahandlers/idatahandler.py']; jsonmod=modules['data/history/datahandlers/jsondatahandler.py']
 base=vars(data).get('IDataHandler');handler=vars(jsonmod).get('JsonDataHandler')
 need(isinstance(base,type) and isinstance(handler,type) and handler.__bases__==(base,) and
      base.__module__==data.__name__ and handler.__module__==jsonmod.__name__ and
      vars(handler).get('_use_zip') is False,'original_JSON_handler_class')
 need(vars(data).get('TradingMode') is tm and vars(data).get('CandleType') is ct and vars(data).get('re') is re,'datahandler_globals')
 regex=vars(base).get('_OHLCV_REGEX')
 need(type(regex) is re.Pattern and regex.pattern==r'^([\w-]+)\-(\d+[a-zA-Z]{1,2})\-?([a-zA-Z_]*)?(?=\.)' and regex.flags==re.UNICODE,'original_filename_regex')
 for name in ('__init__','fix_funding_fee_timeframe','ohlcv_get_available_data','rebuild_pair_from_filename','rebuild_timeframe_from_filename'):
  function(sources['data/history/datahandlers/idatahandler.py'],['IDataHandler',name],base,data)
 for name in ('get_datahandler','get_datahandlerclass'):
  function(sources['data/history/datahandlers/idatahandler.py'],[name],data,data)
 function(sources['data/history/datahandlers/jsondatahandler.py'],['JsonDataHandler','_get_file_extension'],handler,jsonmod)
 validation=modules['configuration/config_validation.py']
 validator=function(sources['configuration/config_validation.py'],['validate_config_consistency'],validation,validation)
 bt=modules['optimize/backtesting.py'];klass=vars(bt).get('Backtesting')
 need(type(klass) is type and klass.__bases__==(object,) and klass.__module__==bt.__name__,'original_Backtesting_class')
 bt_tree,_=member(sources['optimize/backtesting.py'],['Backtesting'])
 bt_methods=[n.name for n in bt_tree.body if type(n) is ast.FunctionDef]
 for name in bt_methods:function(sources['optimize/backtesting.py'],['Backtesting',name],klass,bt)
 need(not any(type(v) is types.FunctionType and key not in bt_methods for key,v in vars(klass).items()),'undeclared_Backtesting_method')
 need(vars(bt).get('migrate_data') is migrate and vars(bt).get('validate_config_consistency') is validator,'Backtesting_callee_identity')
 for rel,name,methods in (
   ('resolvers/exchange_resolver.py','ExchangeResolver',('load_exchange','_load_exchange')),
   ('resolvers/strategy_resolver.py','StrategyResolver',('load_strategy',)),
   ('data/dataprovider.py','DataProvider',('__init__',)),
   ('plugins/pairlistmanager.py','PairListManager',('__init__',)),
   ('exchange/binance.py','Binance',('load_leverage_tiers',))):
  mod=modules[rel];cls=vars(mod).get(name)
  need(isinstance(cls,type) and cls.__module__==mod.__name__,'original_direct_helper_class')
  for method in methods:function(sources[rel],[name,method],cls,mod)
  if name!='Binance':need(vars(bt).get(name) is cls,'Backtesting_direct_helper_pointer')
 timeframe=modules['exchange/exchange_utils_timeframe.py']
 seconds=function(sources['exchange/exchange_utils_timeframe.py'],['timeframe_to_seconds'],timeframe,timeframe)
 need(vars(data).get('timeframe_to_seconds') is seconds and vars(bt).get('timeframe_to_seconds') is seconds,'original_timeframe_pointer')
 ccxt=vars(timeframe).get('ccxt')
 need(type(ccxt) is types.ModuleType and ccxt.__name__=='ccxt' and sys.modules.get('ccxt') is ccxt,'original_ccxt_module_pointer')
 for source in sources.values():need(shape(source['path'].lstat())==source['shape'],'source_final_changed')
 return {'schema':'FT9_loaded_constructor_migration_subset_r5','loaded_subset_match':True,
         'source_sha256':{key:value[1] for key,value in PINS.items()},
         'original_Backtesting_methods_checked':len(bt_methods),
         'complete_constructor_helper_graph':False,'dependency_installation_authority':'ORIGINAL_READ_RUNTIME_BINDING_REQUIRED_BY_PARENT',
         'native_readonly_proven':False,'execution_eligible':False}
