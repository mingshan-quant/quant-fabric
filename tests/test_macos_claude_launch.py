"""No subscription, SSH, Git mutation, launchctl or real network in these tests."""
import hashlib,json,sys,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from tools import macos_claude_launch as L


def response(value,returncode=0,stderr=b'original-stderr'):
    return subprocess.CompletedProcess([],returncode,json.dumps(value).encode(),stderr)


def node(n,body=None,issue=228,updated='2026-11-12T10:00:00Z'):
    return dict(id='IC_'+str(n),url=f'https://github.com/{L.REPOSITORY}/issues/{issue}#issuecomment-{n}',
        createdAt='2026-11-12T09:00:00Z',updatedAt=updated,author={'login':'original-author'},body=body or 'original-'+str(n))


def page(ids,more=False,issue=228,body=None):
    return response({'data':{'repository':{'issue':{'url':f'https://github.com/{L.REPOSITORY}/issues/{issue}',
        'comments':{'pageInfo':{'hasNextPage':more,'endCursor':'C'+str(ids[-1])if ids else None},
                    'edges':[{'cursor':'C'+str(n),'node':node(n,body,issue)}for n in ids]}}}}})


def rest(n,body='changed original',issue=228):
    v=node(n,body,issue,updated='2026-11-12T11:00:00Z')
    return response(dict(id=n,node_id=v['id'],html_url=v['url'],body=v['body'],user=v['author'],
        created_at=v['createdAt'],updated_at=v['updatedAt'],issue_url=f'https://api.github.com/repos/{L.REPOSITORY}/issues/{issue}'))


def saved(n=10,pending=None,issue=228):
    return dict(schema_version=1,issue_number=issue,read_comment_id=n,cursor='C'+str(n),
        baseline={'kind':'ACKNOWLEDGED_CURSOR'},pending=pending or {})


def output(receipt,pending=(),error=False):
    return {'stdout':json.dumps({'is_error':error,'result':'field originals checked\nQF_COMMENT_READ '+
        json.dumps({'read_through':receipt['read_through'],'unresolved':list(pending)})}).encode()}


class ClaudeLaunch(unittest.TestCase):
    def api(self,pages,pending=None,queue=None,issue=228):
        pages=iter(pages);pending=pending or {}
        def run(command,**kwargs):
            self.assertEqual(kwargs,{'capture_output':True,'timeout':30})
            if command[2]==f'repos/{L.REPOSITORY}/issues/233':
                return response({'body':queue if queue is not None else f'现役互督入口：[当前](https://github.com/{L.REPOSITORY}/issues/{issue})\n'})
            if command[2]=='graphql':return next(pages)
            return pending[int(command[2].rsplit('/',1)[1])]
        return run

    def test_continuous_and_preexisting_logs_keep_latest_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out"
            path.write_bytes(b"previous-" * 30)
            L.append_tail(path, b"", 100)
            self.assertEqual(path.stat().st_size, 100)
            for chunk in (b"x" * 40, b"last" * 45):
                expected = (path.read_bytes() + chunk)[-100:]
                L.append_tail(path, chunk, 100)
                self.assertEqual(path.read_bytes(), expected)

    def test_child_exit_and_both_streams_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / n for n in ("stdout", "stderr")]
            rc = L.bounded_process([sys.executable, "-c",
                "import sys;print('observed');print('original-error',file=sys.stderr);sys.exit(7)"], paths)
            self.assertEqual(rc, 7)
            self.assertEqual(paths[0].read_bytes(), b"observed\n")
            self.assertEqual(paths[1].read_bytes(), b"original-error\n")

    def test_large_comment_input_is_complete_while_both_output_pipes_fill(self):
        payload = ("original-body-\u539f\u6587\n" * 20000).encode()
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / n for n in ("stdout", "stderr")]
            rc = L.bounded_process([sys.executable, "-c",
                "import hashlib,os,signal,sys;signal.alarm(10);"
                "os.write(1,b'x'*80000);os.write(2,b'y'*80000);"
                "data=sys.stdin.buffer.read();print(hashlib.sha256(data).hexdigest())"], paths, payload)
            self.assertEqual(rc, 0)
            self.assertEqual(paths[0].read_bytes(), b"x" * 80000 + hashlib.sha256(payload).hexdigest().encode() + b"\n")
            self.assertEqual(paths[1].read_bytes(), b"y" * 80000)

    def test_closed_input_records_unknown_and_keeps_child_output(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / n for n in ("stdout", "stderr")]
            rc = L.bounded_process([sys.executable, "-c",
                "import os;os.close(0);print('other-checks-continue')"], paths, b"original" * 100000)
            self.assertEqual(rc, 0)
            self.assertEqual(paths[0].read_bytes(), b"other-checks-continue\n")
            self.assertIn(b"comment stdin UNKNOWN:", paths[1].read_bytes())

    def test_more_than_six_pages_are_complete_and_first_baseline_is_beginning(self):
        body='原始首行\n'+'完整正文'*1000+'\n原始末行'
        with patch.object(L.subprocess,'run',side_effect=self.api([page([n],n<7,body=body)for n in range(1,8)]))as run:
            receipt=L.latest_comments()
        self.assertEqual(receipt['status'],'READ');self.assertEqual(receipt['page_count'],7)
        self.assertEqual(receipt['baseline'],{'kind':'BEGINNING','previous_issue':None})
        self.assertEqual(receipt['after_comment_id'],0);self.assertEqual(receipt['read_through'],7)
        self.assertEqual([n['comment_id']for n in receipt['comments']['nodes']],list(range(1,8)))
        self.assertTrue(all(n['body']==body for n in receipt['comments']['nodes']))
        queries=[call.args[0]for call in run.call_args_list if call.args[0][2]=='graphql']
        self.assertIn('comments(first:100,after:$after)',queries[0][4])
        self.assertNotIn('after=C0',queries[0]);self.assertEqual(queries[-1][-1],'after=C6')

    def test_real_queue_header_accepts_inline_bold_pointer(self):
        header='Main232｜原账565｜**现役互督入口：** [#228](https://github.com/aba415319ming/quant-fabric/issues/228)。**主线：Hub继续。**\n其他队列项'
        with patch.object(L.subprocess,'run',side_effect=self.api([page([])],queue=header)):
            self.assertEqual(L.latest_comments()['issue_number'],228)

    def history(self,count,body):
        def run(command,**kwargs):
            if command[2]==f'repos/{L.REPOSITORY}/issues/233':
                return response({'body':'Main232｜原账565｜**现役互督入口：** [#228](https://github.com/aba415319ming/quant-fabric/issues/228)。**主线：TEST**'})
            after=next((part for part in command if part.startswith('after=')),None)
            first=int(after.removeprefix('after=C'))+1 if after else 1
            return page(list(range(first,count+1)),body=body)
        return run

    def test_beginning_is_batched_by_complete_material_and_resumes_midpage(self):
        body='完整中文正文'*3000
        previous=None;seen=[];batches=0
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json'
            while True:
                with patch.object(L.subprocess,'run',side_effect=self.history(11,body)):
                    receipt=L.latest_comments(previous,fixed_prompt_bytes=12000)
                self.assertEqual(receipt['status'],'READ')
                self.assertLessEqual(12000+len(L._input(receipt)),200000)
                nodes=receipt['comments']['nodes'];self.assertTrue(nodes)
                self.assertTrue(all(n['body']==body for n in nodes))
                seen.extend(n['comment_id']for n in nodes);batches+=1
                self.assertEqual(receipt['cursor'],'C'+str(seen[-1]))
                self.assertTrue(L.commit_read(path,previous,receipt,0,output(receipt)))
                previous=L._state(path)
                if not receipt['has_more']:break
                self.assertLess(batches,11)
            self.assertEqual(seen,list(range(1,12)));self.assertGreater(batches,1)
        with patch.object(L.subprocess,'run',side_effect=self.history(11,body)):
            fewer=L.latest_comments(fixed_prompt_bytes=150000)
        self.assertEqual(fewer['status'],'READ')
        self.assertLess(len(fewer['comments']['nodes']),11//batches+1)
        self.assertLessEqual(150000+len(L._input(fewer)),200000)

    def test_oversized_single_comment_is_missing_not_truncated_or_retried_to_claude(self):
        body='不可截断原文'*20000
        with patch.object(L.subprocess,'run',side_effect=self.history(2,body)):
            receipt=L.latest_comments(fixed_prompt_bytes=10000)
        self.assertEqual(receipt['status'],'READ');self.assertTrue(receipt['has_more'])
        self.assertEqual(receipt['read_through'],0);self.assertIsNone(receipt['cursor'])
        self.assertEqual(receipt['comments']['nodes'],[])
        self.assertEqual(receipt['gap']['reason'],'COMMENT_EXCEEDS_MATERIAL_BUDGET')
        self.assertEqual(receipt['gap']['comment_id'],1)
        self.assertEqual(receipt['gap']['body_bytes'],len(body.encode()))
        self.assertNotIn('不可截断原文',L._input(receipt).decode())
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json'
            self.assertTrue(L.commit_read(path,None,receipt,0,output(receipt)))
            state=L._state(path);before=path.stat().st_mtime_ns
            with patch.object(L.subprocess,'run',side_effect=self.history(2,body)):
                same=L.latest_comments(state,fixed_prompt_bytes=10000)
            self.assertFalse(L.commit_read(path,state,same,0,output(same)))
            self.assertEqual(path.stat().st_mtime_ns,before)
            self.assertEqual(state['read_comment_id'],0)

    def test_deferred_pending_edits_survive_partial_batch_ack(self):
        previous=saved(pending={str(n):L._fingerprint(dict(node(n,'old'),issue_number=228))for n in (5,6)})
        with patch.object(L.subprocess,'run',side_effect=self.api([page([11])],{5:rest(5,'旧'*14000),6:rest(6,'旧'*14000)})):
            receipt=L.latest_comments(previous,fixed_prompt_bytes=1000,material_limit=70000)
        self.assertEqual(receipt['status'],'READ');self.assertTrue(receipt['has_more'])
        self.assertEqual(receipt['updated_pending_ids'],[5]);self.assertEqual(receipt['pending_deferred_count'],1)
        self.assertEqual(receipt['read_through'],11)
        self.assertLessEqual(1000+len(L._input(receipt)),70000)
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';path.write_text(json.dumps(previous))
            self.assertTrue(L.commit_read(path,previous,receipt,0,output(receipt)))
            state=L._state(path);self.assertEqual(set(state['pending']),{'6'})
            with patch.object(L.subprocess,'run',side_effect=self.api([page([])],{6:rest(6,'旧'*14000)})):
                following=L.latest_comments(state,fixed_prompt_bytes=1000,material_limit=70000)
            self.assertEqual(following['updated_pending_ids'],[6])
            self.assertEqual(following['read_through'],11)
            self.assertFalse(following['has_more'])

    def test_oversized_pending_is_kept_while_unrelated_new_comments_continue(self):
        previous=saved(pending={'5':L._fingerprint(dict(node(5,'old'),issue_number=228))})
        with patch.object(L.subprocess,'run',side_effect=self.api([page([11])],{5:rest(5,'大'*100000)})):
            receipt=L.latest_comments(previous,fixed_prompt_bytes=20000)
        self.assertEqual(receipt['status'],'READ');self.assertEqual(receipt['read_through'],11)
        self.assertEqual(receipt['gap']['comment_id'],5);self.assertEqual(receipt['pending_deferred_count'],1)
        self.assertEqual([n['comment_id']for n in receipt['comments']['nodes']],[11])
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';path.write_text(json.dumps(previous))
            L.commit_read(path,previous,receipt,0,output(receipt))
            self.assertEqual(L._state(path)['pending'],previous['pending'])

    def test_fixed_prompt_alone_over_budget_never_starts_claude(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);(root/'docs').mkdir();(root/'docs/CLAUDE_FIELD_CHECK.md').write_text('固定正文'*20000)
            settings=root/'settings.json';settings.write_text(json.dumps({'permissions':{'allow':['Read']}}))
            args=['launcher','field-check','--claude','/fixed/claude','--project',folder,'--logs',folder,'--settings',str(settings),'--evidence',folder]
            with patch.object(sys,'argv',args),patch.object(L.os,'chdir'),patch.object(L,'fast_forward'), \
                 patch.object(L.subprocess,'run',side_effect=self.api([])),patch.object(L,'bounded_process')as start:
                self.assertEqual(L.main(),1)
            start.assert_not_called();self.assertFalse((root/L.STATE_NAME).exists())
            self.assertIn('material_budget',(root/'quant-fabric-claude-field-check.stderr.log').read_text())

    def test_actual_read_cursor_and_large_numeric_id_are_used(self):
        n=6_900_000_001
        with patch.object(L.subprocess,'run',side_effect=self.api([page([n])]))as run:
            receipt=L.latest_comments(saved(6_900_000_000))
        self.assertEqual(receipt['read_through'],n)
        self.assertEqual(run.call_args_list[-1].args[0][-1],'after=C6900000000')
        self.assertEqual(receipt['comments']['nodes'][0]['comment_id'],n)

    def test_explicit_main_baseline_without_edge_cursor_is_located_once(self):
        prior=saved(3);prior['cursor']=None;prior['baseline']={'kind':'MAIN_ORIGINAL_READ_RECEIPT','evidence':'existing-local-log'}
        with patch.object(L.subprocess,'run',side_effect=self.api([page([1,2],True),page([3,4])])):
            receipt=L.latest_comments(prior)
        self.assertEqual(receipt['read_through'],4)
        self.assertEqual([n['comment_id']for n in receipt['comments']['nodes']],[4])
        with patch.object(L.subprocess,'run',side_effect=self.api([page([1,2])])):
            missing=L.latest_comments(prior)
        self.assertEqual(missing['status'],'UNKNOWN');self.assertIn('baseline_id_not_found',missing['error'])

    def test_second_page_failure_keeps_original_and_is_not_a_complete_read(self):
        failed=subprocess.CompletedProcess([],1,b'original partial second page',b'original denied')
        with patch.object(L.subprocess,'run',side_effect=self.api([page([1],True),failed])):
            receipt=L.latest_comments()
        self.assertEqual(receipt['status'],'UNKNOWN');self.assertEqual(receipt['returncode'],1)
        self.assertEqual(receipt['stdout'],'original partial second page');self.assertEqual(receipt['stderr'],'original denied')

    def test_github_errors_bad_json_and_transport_failures_are_unknown(self):
        bad=[response({'errors':[{'message':'original GraphQL error'}]}),
             subprocess.CompletedProcess([],0,b'original broken json',b'parser stderr')]
        for item in bad:
            with self.subTest(item=item),patch.object(L.subprocess,'run',side_effect=self.api([item])):
                receipt=L.latest_comments()
            self.assertEqual(receipt['status'],'UNKNOWN');self.assertIn('stdout',receipt)
        for error in (FileNotFoundError('original gh absent'),subprocess.TimeoutExpired(['gh'],30,output=b'partial',stderr=b'timeout')):
            with self.subTest(error=error),patch.object(L.subprocess,'run',side_effect=error):
                receipt=L.latest_comments()
            self.assertEqual(receipt['status'],'UNKNOWN');self.assertEqual(receipt['error'],str(error))

    def test_current_issue_requires_the_unique_queue_pointer_and_no_fallback(self):
        for body in ('no pointer','现役互督入口：https://github.com/other/repo/issues/228',
                     f'现役互督入口：https://github.com/{L.REPOSITORY}/issues/228｜现役互督入口：https://github.com/{L.REPOSITORY}/issues/229'):
            with self.subTest(body=body),patch.object(L.subprocess,'run',side_effect=self.api([],queue=body)):
                self.assertEqual(L.latest_comments()['status'],'UNKNOWN')
        with patch.object(L.subprocess,'run',side_effect=self.api([page([20],issue=300)],issue=300)):
            self.assertEqual(L.latest_comments(saved())['issue_number'],300)
        with patch.object(L.subprocess,'run',side_effect=self.api([page([])],queue=f'**现役互督入口：** [当前](https://github.com/{L.REPOSITORY}/issues/228)')):
            self.assertEqual(L.latest_comments()['issue_number'],228)

    def test_old_unresolved_edit_is_delivered_and_not_mistaken_for_new_cursor(self):
        previous=saved(pending={'5':L._fingerprint(dict(node(5,'old'),issue_number=228))})
        with patch.object(L.subprocess,'run',side_effect=self.api([page([])],{5:rest(5)})):
            receipt=L.latest_comments(previous)
        self.assertEqual(receipt['status'],'READ');self.assertEqual(receipt['read_through'],10)
        self.assertEqual(receipt['updated_pending_ids'],[5]);self.assertEqual(receipt['comments']['nodes'][0]['body'],'changed original')
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';path.write_text(json.dumps(previous))
            self.assertTrue(L.commit_read(path,previous,receipt,0,output(receipt,[5])))
            state=json.loads(path.read_bytes());self.assertEqual(state['read_comment_id'],10)
            self.assertNotEqual(state['pending']['5'],previous['pending']['5'])
            with patch.object(L.subprocess,'run',side_effect=self.api([page([])],{5:rest(5)})):
                repeated=L.latest_comments(state)
            self.assertEqual(repeated['comments']['nodes'][0]['body'],'changed original')
            self.assertEqual(repeated['updated_pending_ids'],[])
            before=path.stat().st_mtime_ns
            self.assertFalse(L.commit_read(path,state,repeated,0,output(repeated,[5])))
            self.assertEqual(path.stat().st_mtime_ns,before)

    def test_unchanged_old_finding_can_close_after_new_evidence_without_editing_history(self):
        old=rest(5,'original finding');raw=json.loads(old.stdout)
        prior_node=node(5,'original finding',updated=raw['updated_at'])
        previous=saved(pending={'5':L._fingerprint(dict(prior_node,issue_number=228))})
        with patch.object(L.subprocess,'run',side_effect=self.api([page([11],body='repair evidence for finding 5')],{5:old})):
            receipt=L.latest_comments(previous)
        self.assertEqual({n['comment_id']for n in receipt['comments']['nodes']},{5,11})
        self.assertEqual(receipt['updated_pending_ids'],[])
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';path.write_text(json.dumps(previous))
            self.assertTrue(L.commit_read(path,previous,receipt,0,output(receipt)))
            state=L._state(path);self.assertEqual(state['read_comment_id'],11);self.assertEqual(state['pending'],{})


    def test_large_open_findings_rotate_and_new_evidence_progresses_within_two_acks(self):
        originals={n:node(n,letter*90000)for n,letter in ((5,'p'),(6,'q'),(11,'n'),(12,'m'),(13,'k'))}
        previous=saved(pending={str(n):L._fingerprint(dict(originals[n],issue_number=228))for n in (5,6)})
        def api(command,**kwargs):
            if command[2]=='graphql':
                after=int(next(part for part in command if part.startswith('after=C')).removeprefix('after=C'))
                ids=[n for n in (11,12,13)if n>after]
                return response({'data':{'repository':{'issue':{'url':f'https://github.com/{L.REPOSITORY}/issues/228',
                    'comments':{'pageInfo':{'hasNextPage':False,'endCursor':'C13'},
                                'edges':[{'cursor':'C'+str(n),'node':originals[n]}for n in ids]}}}}})
            n=int(command[2].rsplit('/',1)[1]);v=originals[n]
            return response(dict(id=n,node_id=v['id'],html_url=v['url'],created_at=v['createdAt'],updated_at=v['updatedAt'],
                user=v['author'],body=v['body'],issue_url=f'https://api.github.com/repos/{L.REPOSITORY}/issues/228'))
        observed=[]
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';path.write_text(json.dumps(previous,sort_keys=True))
            for _ in range(4):
                with patch.object(L.subprocess,'run',side_effect=api):
                    receipt=L.latest_comments(previous,issue=228,fixed_prompt_bytes=39341)
                self.assertEqual(receipt['status'],'READ');self.assertLessEqual(39341+len(L._input(receipt)),200000)
                nodes=receipt['comments']['nodes'];self.assertEqual(len(nodes),1)
                self.assertEqual(nodes[0]['body'],originals[nodes[0]['comment_id']]['body'])
                ids=[n['comment_id']for n in nodes];observed+=ids
                unresolved=[n for n in ids if n in (5,6)]
                self.assertTrue(L.commit_read(path,previous,receipt,0,output(receipt,unresolved)))
                previous=L._state(path);self.assertEqual(set(previous['pending']),{'5','6'})
            self.assertEqual(observed,[11,5,12,6]);self.assertEqual(previous['read_comment_id'],12)
            self.assertEqual(previous['pending_review_after'],6);self.assertFalse(previous['pending_first'])

    def test_oversized_old_original_rotates_as_gap_without_claiming_it_read(self):
        previous=saved(pending={str(n):L._fingerprint(dict(node(n,'old'),issue_number=228))for n in (5,6)})
        responses={5:rest(5,'big'*100000),6:rest(6,'normal old finding')}
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';path.write_text(json.dumps(previous))
            with patch.object(L.subprocess,'run',side_effect=self.api([page([])],responses)):
                first=L.latest_comments(previous)
            self.assertEqual(first['comments']['nodes'],[]);self.assertEqual(first['gap']['comment_id'],5)
            self.assertTrue(L.commit_read(path,previous,first,0,output(first)))
            state=L._state(path);self.assertEqual(state['pending_review_after'],5)
            self.assertEqual(state['read_comment_id'],10);self.assertEqual(state['pending'],previous['pending'])
            with patch.object(L.subprocess,'run',side_effect=self.api([page([])],responses)):
                following=L.latest_comments(state)
            self.assertEqual([n['comment_id']for n in following['comments']['nodes']],[6])
            self.assertEqual(following['read_through'],10)

    def test_review_turn_and_rotation_only_commit_with_successful_full_ack(self):
        old=rest(5,'original finding');raw=json.loads(old.stdout)
        prior_node=node(5,'original finding',updated=raw['updated_at'])
        previous=saved(pending={'5':L._fingerprint(dict(prior_node,issue_number=228))})
        with patch.object(L.subprocess,'run',side_effect=self.api([page([11])],{5:old})):
            receipt=L.latest_comments(previous)
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';path.write_text(json.dumps(previous));before=path.read_bytes()
            for code,capture in ((7,output(receipt,[5])),(0,output(receipt,[5],error=True)),
                                 (0,{'stdout':b'{"is_error":false,"result":"not fully read"}'})):
                try:L.commit_read(path,previous,receipt,code,capture)
                except ValueError:pass
                self.assertEqual(path.read_bytes(),before)
            self.assertTrue(L.commit_read(path,previous,receipt,0,output(receipt,[5])))
            state=L._state(path);self.assertEqual(state['pending_review_after'],5)
            self.assertTrue(state['pending_first']);self.assertEqual(state['read_comment_id'],11)

    def test_only_successful_explicit_full_read_ack_advances(self):
        with patch.object(L.subprocess,'run',side_effect=self.api([page([11,12])])):
            receipt=L.latest_comments(saved())
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';previous=saved();path.write_text(json.dumps(previous));raw=path.read_bytes()
            for capture,code in ((output(receipt),7),(output(receipt,error=True),0),
                                 ({'stdout':b'{"is_error":false,"result":"no read receipt"}'},0),
                                 ({**output(receipt),'input_failed':True},0),({**output(receipt),'overflow':True},0)):
                with self.subTest(capture=capture,code=code):
                    try:L.commit_read(path,previous,receipt,code,capture)
                    except ValueError:pass
                    self.assertEqual(path.read_bytes(),raw)
            self.assertTrue(L.commit_read(path,previous,receipt,0,output(receipt,[11])))
            self.assertEqual(json.loads(path.read_bytes())['read_comment_id'],12)
            self.assertEqual(set(json.loads(path.read_bytes())['pending']),{'11'})

    def test_unchanged_state_is_not_rewritten_or_notified(self):
        previous=saved();
        with patch.object(L.subprocess,'run',side_effect=self.api([page([])]))as api:
            receipt=L.latest_comments(previous)
        self.assertFalse(receipt['changed']);self.assertEqual(receipt['comments']['nodes'],[])
        self.assertTrue(all('POST'not in call.args[0]for call in api.call_args_list))
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';path.write_text(json.dumps(previous,indent=2));before=path.stat().st_mtime_ns
            with patch.object(L.os,'replace')as replace:
                self.assertFalse(L.commit_read(path,previous,receipt,0,output(receipt)))
            replace.assert_not_called();self.assertEqual(path.stat().st_mtime_ns,before)

    def test_no_unknown_partial_prefetch_or_concurrent_writer_moves_cursor(self):
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'state.json';previous=saved();path.write_text(json.dumps(previous))
            self.assertFalse(L.commit_read(path,previous,{'status':'UNKNOWN'},0,{}))
            with patch.object(L.subprocess,'run',side_effect=self.api([page([11])])):
                receipt=L.latest_comments(previous)
            path.write_text(json.dumps(saved(12)))
            with self.assertRaisesRegex(ValueError,'changed_inspect_only'):
                L.commit_read(path,previous,receipt,0,output(receipt))
            self.assertEqual(json.loads(path.read_bytes())['read_comment_id'],12)

    def test_current_issue_permissions_are_exact_and_truncated_alias_removed(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);(root/'docs').mkdir();(root/'docs/CLAUDE_FIELD_CHECK.md').write_text('Owner original')
            settings=root/'settings.json';settings.write_text(json.dumps({'permissions':{'allow':[
                'Bash(gh api --method POST repos/aba415319ming/quant-fabric/issues/228/comments *)',
                "Bash(gh issue view 228 --repo aba415319ming/quant-fabric --json comments --jq '.comments[-8:]')"]}}))
            command=L.field_command('/fixed/claude',root,settings,issue=300)
            value=json.loads(command[command.index('--settings')+1])
            self.assertEqual(value['permissions']['allow'],['Bash(gh api --method POST repos/aba415319ming/quant-fabric/issues/300/comments *)'])
            self.assertNotIn('最新6条',command[command.index('--append-system-prompt')+1])

    def test_main_still_runs_field_checks_on_prefetch_failure_without_cursor(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);(root/'docs').mkdir();(root/'docs/CLAUDE_FIELD_CHECK.md').write_text('Owner original')
            settings=root/'settings.json';settings.write_text(json.dumps({'permissions':{'allow':['Read']}}))
            args=['launcher','field-check','--claude','/fixed/claude','--project',folder,'--logs',folder,'--settings',str(settings),'--evidence',folder]
            with patch.object(sys,'argv',args),patch.object(L.os,'chdir'),patch.object(L,'fast_forward'), \
                 patch.object(L,'current_issue',return_value=228), \
                 patch.object(L,'latest_comments',return_value={'status':'UNKNOWN','error':'original forbidden step'}), \
                 patch.object(L,'bounded_process',return_value=0)as start:
                self.assertEqual(L.main(),0)
            self.assertEqual(json.loads(start.call_args.args[2])['status'],'UNKNOWN')
            self.assertFalse((root/L.STATE_NAME).exists())
            self.assertIn('original forbidden step',(root/'quant-fabric-claude-field-check.stderr.log').read_text())

    def test_real_process_delivery_and_success_or_failure_control_checkpoint(self):
        for returncode in (0,7):
            with self.subTest(returncode=returncode),tempfile.TemporaryDirectory()as folder:
                root=Path(folder);(root/'docs').mkdir();(root/'docs/CLAUDE_FIELD_CHECK.md').write_text('Owner original')
                settings=root/'settings.json';settings.write_text(json.dumps({'permissions':{'allow':['Read']}}))
                args=['launcher','field-check','--claude','/fixed/claude','--project',folder,'--logs',folder,'--settings',str(settings),'--evidence',folder]
                code="import sys,json;r=json.load(sys.stdin);print(json.dumps({'is_error':False,'result':'QF_COMMENT_READ '+json.dumps({'read_through':r['read_through'],'unresolved':[11]})}));sys.exit("+str(returncode)+")"
                with patch.object(sys,'argv',args),patch.object(L.os,'chdir'),patch.object(L,'fast_forward'), \
                     patch.object(L.subprocess,'run',side_effect=self.api([page([11])])), \
                     patch.object(L,'field_command',return_value=[sys.executable,'-c',code]):
                    self.assertEqual(L.main(),returncode)
                path=root/L.STATE_NAME
                self.assertEqual(path.exists(),returncode==0)
                if returncode==0:
                    state=json.loads(path.read_bytes());self.assertEqual(state['read_comment_id'],11)
                    self.assertEqual(set(state['pending']),{'11'})

    def test_field_uses_original_prompt_and_no_interactive_or_mcp_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root / "docs").mkdir()
            (root / "docs/CLAUDE_FIELD_CHECK.md").write_text("Owner original\n")
            settings = root / "settings.json"
            settings.write_text(json.dumps({"permissions": {"allow": ["Bash(git status)"]}}))
            argv = L.field_command("/fixed/claude", root, settings)
            self.assertEqual(argv[:3], ["/fixed/claude", "-p", "Owner original\n"])
            self.assertEqual(argv[argv.index("--permission-prompts") + 1], "none")
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
            self.assertNotIn("--bare", argv)
            self.assertIn("--strict-mcp-config", argv)

    def test_dirty_or_wrong_branch_does_not_fetch_or_start_claude(self):
        for outputs in ([b"private-branch\n"], [b"main\n", b" M tracked.py\n"]):
            with self.subTest(outputs=outputs), patch.object(L.subprocess, "check_output", side_effect=outputs), \
                    patch.object(L.subprocess, "run") as run:
                with self.assertRaises(RuntimeError):
                    L.fast_forward(Path("/inert"))
                run.assert_not_called()
