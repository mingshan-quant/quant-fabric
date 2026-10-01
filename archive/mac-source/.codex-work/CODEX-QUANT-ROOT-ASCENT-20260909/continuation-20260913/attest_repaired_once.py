"""Successor for a proved probe defect; no replay of the settled 112 task."""
from attest_routing_once import CODE
from deploy_worker import run,save
if __name__=='__main__':
 code=CODE.replace('1.1.23.112','1.1.23.113').replace(
  'root-ascent-20260909-dsh-routing-attestation-20260913',
  'root-ascent-20260909-dsh-routing-attestation-20260913-home-successor-001')
 save('routing-repaired-admission.json',run(code,limit=80))
