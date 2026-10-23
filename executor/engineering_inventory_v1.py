"""Opt-in bounded inventory review receiver. Never changes Source file policy."""
from datetime import datetime,timezone
import fcntl
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from producer.contract_v1 import ContractError,IDENTIFIER,canonical,sha256,strict_json,utc,verify
from producer import engineering_inventory_v1 as contract
from executor.engineering_source_v1 import (MAX_NONCES,RESERVE,protected_dir,publish_nonce,read_small,write_once,bounded_body)

MAX_INVENTORIES=8
MAX_STORE=400_000


def need(ok,reason):
    if not ok:raise ContractError(reason)


class InventoryReviewReceiver:
    def __init__(self,directory,key_lookup,*,producer_id,clock=None,free_bytes=None):
        need(type(producer_id) is str and IDENTIFIER.fullmatch(producer_id),'inventory_producer_scope')
        self.producer_id,self.key_lookup=producer_id,key_lookup
        self.clock=clock or (lambda:datetime.now(timezone.utc))
        self.directory=protected_dir(protected_dir(directory)/producer_id)
        self.inventories=protected_dir(self.directory/'inventories')
        self.nonces=protected_dir(self.directory/'inventory-nonces')
        self.free_bytes=free_bytes or (lambda:shutil.disk_usage(self.directory).free)

    def authenticate(self,raw):
        try:
            e=strict_json(raw,limit=4096)
            need(type(e) is dict and set(e)==contract.ENVELOPE_KEYS and canonical(e)==raw
                 and type(e['schema_version']) is int and e['schema_version']==1 and e['domain']==contract.DOMAIN
                 and e['method']=='POST' and e['path']==contract.PATH and e['producer_id']==self.producer_id,
                 'inventory_auth_binding')
            need(type(e['inventory_bytes']) is int and 0<e['inventory_bytes']<=contract.MAX_DOCUMENT
                 and type(e['inventory_sha256']) is str and contract.HASH.fullmatch(e['inventory_sha256'])
                 and type(e['nonce']) is str and re.fullmatch(r'[0-9a-f]{32}',e['nonce']),'inventory_auth_fields')
            need(0<=(self.clock()-utc(e['generated_at'])).total_seconds()<=300,'inventory_auth_time')
            verify(e,self.key_lookup(self.producer_id))
            return e
        except ContractError:
            raise ContractError('inventory_auth_rejected') from None

    def receive(self,raw_envelope,raw):
        e=self.authenticate(raw_envelope)
        need(type(raw) is bytes and len(raw)==e['inventory_bytes'] and sha256(raw)==e['inventory_sha256'],
             'inventory_document_binding')
        contract.validate_document(raw)
        digest=e['inventory_sha256'];target=self.inventories/digest;nonce=self.nonces/(e['nonce']+'.json')
        fd=os.open(self.directory/'source.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            st=os.fstat(fd)
            need(stat.S_ISREG(st.st_mode) and st.st_uid==os.geteuid() and not st.st_mode&0o077,'inventory_lock_boundary')
            fcntl.flock(fd,fcntl.LOCK_EX)
            need(not any(p.name.startswith('.inventory-stage-') for p in self.directory.iterdir()),
                 'inventory_incomplete_review_requires_local_reconcile')
            if nonce.exists():
                binding=strict_json(read_small(nonce))
                need(type(binding) is dict and set(binding)=={'inventory_sha256'} and binding['inventory_sha256']==digest,
                     'inventory_nonce_replay_or_corrupt')
            else:need(len(list(self.nonces.iterdir()))<MAX_NONCES,'inventory_nonce_capacity')
            receipt={'receipt_id':'inventory-'+sha256((self.producer_id+':'+digest).encode()),
                     'inventory_sha256':digest,'status':'RECEIVED_FOR_REVIEW'}
            duplicate=target.exists()
            if duplicate:
                need(target.resolve(strict=True)==target and target.is_dir()
                     and read_small(target/'inventory.json')==raw and read_small(target/'receipt.json')==canonical(receipt),
                     'inventory_existing_binding')
            else:
                folders=list(self.inventories.iterdir())
                need(all(p.is_dir() and p.resolve(strict=True)==p for p in folders),'inventory_store_boundary')
                used=sum(len(read_small(p/'inventory.json')) for p in folders)
                need(len(folders)<MAX_INVENTORIES and used+len(raw)<=MAX_STORE,'inventory_store_capacity')
            if not duplicate or not nonce.exists():
                need(self.free_bytes()-len(raw)-8192>=RESERVE,'inventory_disk_reserve')
            if not nonce.exists():
                publish_nonce(nonce,canonical({'inventory_sha256':digest}))
            if not duplicate:
                stage=Path(tempfile.mkdtemp(prefix='.inventory-stage-',dir=self.directory))
                try:
                    write_once(stage/'inventory.json',raw);write_once(stage/'receipt.json',canonical(receipt))
                    os.rename(stage,target)
                    parent=os.open(self.inventories,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                    try:os.fsync(parent)
                    finally:os.close(parent)
                finally:
                    if stage.exists():shutil.rmtree(stage)
            return {**receipt,'duplicate':duplicate}
        finally:os.close(fd)


def add_inventory_route(routes,receiver):
    from fastapi import HTTPException,Request
    @routes.post(contract.PATH)
    async def inventory_review(request:Request):
        try:
            need(request.url.scheme=='https' and not request.scope.get('query_string'),'inventory_https_no_query')
            need(request.headers.get('content-type','').split(';',1)[0]=='application/json'
                 and request.headers.get('content-encoding','identity')=='identity','inventory_content_type')
            headers=[v for k,v in request.scope['headers'] if k.lower()==contract.HEADER.encode()]
            need(len(headers)==1,'inventory_auth_rejected')
            receiver.authenticate(headers[0])
            return receiver.receive(headers[0],await bounded_body(request,maximum=contract.MAX_DOCUMENT))
        except ContractError as error:
            reason=str(error)
            code=401 if reason.startswith('inventory_auth') else 409 if reason=='inventory_nonce_replay_or_corrupt' else 413 if ('limit' in reason or 'capacity' in reason or reason=='inventory_disk_reserve') else 408 if reason=='source_transport_timeout' else 422
            raise HTTPException(status_code=code,detail=reason) from None
        except (OSError,KeyError):
            raise HTTPException(status_code=503,detail='inventory_review_storage_unavailable') from None
