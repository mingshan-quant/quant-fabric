"""One selector, original FT8/FT9 routes remain explicit."""
from .contract import selected
def validate_request(worker,io,task):
 if selected(task.get('params')):
  from .entry import validate_request as validate
 else:
  from qf_ft9_kernel_parent_r7.entry import validate_request as validate
 return validate(worker,io,task)
