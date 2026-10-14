"""Explicit opt-in API factory for the new fixed read-only current-cut route.

Main's normal source review/adoption and service configuration must select this
factory. It imports the existing exact original API only when create_app is
explicitly called; importing this file does not initialize the application.
No current production file/service, original API function or route is changed
by preparing this source. Original handlers retain their exact definitions.
"""
import importlib,sys
from pathlib import Path
from qf_typed_engine_r1.source import need
from qf_typed_migration_r2 import loaded
import qf_current_eligible_p_r8 as producer

BASE_API=Path('/opt/quant-fabric/06_services/cloud-hub-api/main.py')
BASE_SHA='9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba'


def create_app():
 loaded.module(sys.modules[__name__]);loaded.module(producer)
 need(producer.API_SHA==BASE_SHA and producer.API_SOURCE_PATH==str(BASE_API),
      'eligible_API_factory_original_source_binding_changed')
 producer.read_API_source(BASE_API)
 # Service cwd/PYTHONPATH must select the original normal entry. No arbitrary
 # module, source path, argv or Root is supplied by a task/request.
 api=importlib.import_module('main')
 need(vars(api).get('__file__')==str(BASE_API), 'eligible_API_factory_wrong_original_module')
 producer.prove_api(api)
 receipt=producer.register_route(api)
 need(receipt.get('path')==producer.PATH and receipt.get('existing_routes_replaced') is False,
      'eligible_API_factory_route_changed')
 api.app.state.typed_current_dispatch_source_receipt=receipt
 producer.prove_api(api);loaded.module(sys.modules[__name__]);loaded.module(producer)
 return api.app
