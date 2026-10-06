"""Real Git object/history semantics in a temporary repo; no remotes/network."""
import importlib.util
from pathlib import Path
import tempfile
import time
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('_local_feedback_git',HERE/'candidate/hub_github_delivery.py')
M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)


class LocalGit(M.Git):
    def run(self,*args,**kwargs):
        assert args[0] in {'init','read-tree','hash-object','update-index','write-tree','commit-tree',
                          'ls-tree','show','log','rev-list','merge-base'},'NO_REMOTE_OPERATION'
        return super().run(*args,**kwargs)


class History(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='qf-feedback-real-local-git-',dir='/tmp')
        self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.git=LocalGit(self.root/'cache.git',deadline=time.monotonic()+45)
        self.git.run('init','--bare',str(self.git.cache),limit=1024)
        self.identity='1'*64;self.name='receipts/'+self.identity+'.json'
        self.raw=M.encode({'synthetic':True,'received_at_utc':'2000-01-01T00:00:00+00:00'})
        self.env={'GIT_INDEX_FILE':str(self.root/'index'),'GIT_AUTHOR_NAME':'synthetic offline fixture',
                  'GIT_AUTHOR_EMAIL':'fixture@invalid','GIT_COMMITTER_NAME':'synthetic offline fixture',
                  'GIT_COMMITTER_EMAIL':'fixture@invalid'}

    def commit(self,entries,parent=None):
        self.git.run('read-tree',parent or '--empty',extra_env=self.env)
        for name,raw in entries.items():
            if raw is None:
                self.git.run('update-index','--index-info',
                             data=('0 '+'0'*40+'\t'+name+'\n').encode(),extra_env=self.env)
            else:
                oid=self.git.run('hash-object','-w','--stdin',data=raw,limit=100)[1].decode().strip()
                self.git.run('update-index','--add','--cacheinfo','100644,'+oid+','+name,extra_env=self.env)
        tree=self.git.run('write-tree',extra_env=self.env,limit=100)[1].decode().strip()
        args=['commit-tree',tree]+(['-p',parent] if parent else [])
        return self.git.run(*args,data=b'EXPLICIT SYNTHETIC OFFLINE HISTORY\n',extra_env=self.env,limit=100)[1].decode().strip()

    def test_origin_remains_exact_after_unrelated_real_commit(self):
        origin=self.commit({self.name:self.raw})
        later=self.commit({'receipts/'+'2'*64+'.json':b'EXPLICIT_SYNTHETIC_OTHER_RECEIPT\n'},origin)
        self.assertNotEqual(origin,later)
        self.assertEqual(M.immutable_feedback_receipt(self.git,later,self.identity),(origin,self.raw))
        self.assertIsNone(M.immutable_feedback_receipt(self.git,later,'3'*64))

    def test_rewrite_and_delete_readd_fail_real_history_checks(self):
        origin=self.commit({self.name:self.raw})
        rewrite=self.commit({self.name:M.encode({'synthetic':True,'received_at_utc':'2001-01-01T00:00:00+00:00'})},origin)
        with self.assertRaisesRegex(ValueError,'FEEDBACK_RECEIPT_NOT_IMMUTABLE'):
            M.immutable_feedback_receipt(self.git,rewrite,self.identity)
        deleted=self.commit({self.name:None},origin)
        readded=self.commit({self.name:self.raw},deleted)
        with self.assertRaisesRegex(ValueError,'FEEDBACK_RECEIPT_NOT_IMMUTABLE'):
            M.immutable_feedback_receipt(self.git,readded,self.identity)


if __name__=='__main__':unittest.main()
