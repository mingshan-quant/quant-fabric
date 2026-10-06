"""One original Git.deadline; does not create/reset a 45s or 50s deadline.

The original outer supervisor retains process-group ownership. Additional service
and child calls borrow its group; Git publication consumes the SAME Git instance.
This component does not call any service, child, Git, observer or queue itself.
"""
import math
import time

def require(ok,reason):
    if not ok:raise ValueError('state_budget:'+reason)

class SharedBudget:
    def __init__(self,git,*,clock=time.monotonic,publication_reserve=5.0):
        require(type(git.deadline) in (int,float) and math.isfinite(git.deadline),'ORIGINAL_FINITE_GIT_DEADLINE')
        require(type(publication_reserve) in (int,float) and 0<publication_reserve<=10,'FIXED_FEEDBACK_RESERVE')
        self.git=git;self.deadline=git.deadline;self.clock=clock;self.reserve=publication_reserve
    def remaining(self):
        require(self.git.deadline==self.deadline,'ORIGINAL_DEADLINE_CHANGED')
        return self.deadline-self.clock()
    def allowance(self,maximum,*,cleanup=2.0):
        require(type(maximum) in (int,float) and 0<maximum<=15,'FIXED_PHASE_CAP')
        value=min(maximum,self.remaining()-self.reserve-cleanup)
        require(value>=0.1,'HELD_INSUFFICIENT_ORIGINAL_BUDGET')
        return value
    def run(self,runner,command,env,maximum,limit,*,data=None):
        timeout=self.allowance(maximum)
        # Private sessions could outlive the existing 50s outer group supervisor.
        result=runner(command,env,timeout,limit,data=data,private_group=False)
        require(self.remaining()>self.reserve,'HELD_FEEDBACK_RESERVE_EXHAUSTED')
        return result
    def before_publication(self):
        require(self.remaining()>0,'HELD_ORIGINAL_GIT_DEADLINE_EXPIRED')
        return self.git
