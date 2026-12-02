from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from argparse import Namespace

from verifiers.common import read,write
from verifiers.discrimination import assess,composite
from verifiers.env import snapshot,verify
from verifiers.trajectory import DEFAULT_RUBRIC,prepare_evidence,validate_judgment,validate_rubric,visible_atif


class RubricTests(unittest.TestCase):
    def setUp(self):
        self.rubric=read(DEFAULT_RUBRIC)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/'trace.txt').write_text('Read actual saved workbook; compare with independently calculated values; PASS.')
        write(self.root/'evidence_index.json',{'turn:1':dict(path='trace.txt',evidence_text_path='trace.txt')})

    def detail(self,unknown=False):
        items=[]
        for c in self.rubric['criteria']:
            status='not_applicable' if c['dimension']=='charts' else ('unknown' if unknown else 'pass')
            evidence=[] if status!='pass' else [dict(source_id='turn:1',quote='Read actual saved workbook')]
            items.append(dict(name=c['id'],value=1. if status=='pass' else 0.,reasoning=json.dumps(dict(
                status=status,evidence=evidence,explanation='Unit fixture rationale',improvement=''))))
        return dict(kind='agent',criteria=items)

    def test_six_dimensions_and_frozen_weights(self):
        validate_rubric(self.rubric)
        self.assertEqual(len(self.rubric['dimensions']),6)
        candidate=deepcopy(self.rubric); candidate['version']+=1
        candidate['criteria'][0]['weight']+=1
        with self.assertRaises(ValueError): validate_rubric(candidate,self.rubric)

    def test_unknown_is_not_zero_and_chart_na_does_not_penalize(self):
        report=validate_judgment(self.detail(),self.rubric,self.root)
        self.assertEqual(report['score'],1.)
        self.assertEqual(report['coverage'],1.)
        charts=next(d for d in report['dimensions'] if d['id']=='charts')
        self.assertIsNone(charts['score'])
        unknown=validate_judgment(self.detail(True),self.rubric,self.root)
        self.assertIsNone(unknown['score'])
        self.assertEqual(unknown['status'],'insufficient_evidence')

    def test_rejects_invented_quote_and_failed_judge(self):
        detail=self.detail()
        reason=json.loads(detail['criteria'][0]['reasoning'])
        reason['evidence'][0]['quote']='No such tool output exists'
        detail['criteria'][0]['reasoning']=json.dumps(reason)
        with self.assertRaisesRegex(ValueError,'Unverifiable'): validate_judgment(detail,self.rubric,self.root)
        detail=self.detail(); detail['warnings']=['judge timed out']
        with self.assertRaises(ValueError): validate_judgment(detail,self.rubric,self.root)

    def test_atif_export_excludes_private_reasoning(self):
        text=visible_atif(dict(steps=[dict(step_id=1,source='agent',message='visible text',
            reasoning_content='PRIVATE SENTINEL',tool_calls=[dict(function_name='bash',arguments={'command':'ls'})])]))
        self.assertIn('visible text',text)
        self.assertNotIn('PRIVATE SENTINEL',text)

    def test_partial_trace_does_not_become_complete(self):
        trace=self.root/'partial.txt'; trace.write_text('excerpt')
        evidence=prepare_evidence(self.root/'evidence',trajectory=trace,complete=False)
        self.assertFalse(read(evidence/'context.json')['complete_visible_trace'])


class StoppingTests(unittest.TestCase):
    def samples(self,h,g):
        result=[]
        for model,values in [('hy4',h),('gpt-6.1-sol',g)]:
            for value in values:
                result.append(dict(model=model,termination='completed',execution_validated=True,task_sha256='task1',rubric_sha256='rubric1',
                    reports={'artifact':dict(status='scored',score=value),'env':dict(status='scored',score=1.),
                             'trajectory':dict(status='scored',score=value,coverage=1.)}))
        return result

    def test_requires_real_repeats_and_large_stable_gap(self):
        self.assertFalse(assess(self.samples([.2],[.95]))['stop'])
        self.assertFalse(assess(self.samples([.8,.85,.9],[.85,.9,.95]))['stop'])
        result=assess(self.samples([.2,.25,.3],[.9,.95,1.]))
        self.assertTrue(result['stop'])
        self.assertGreater(result['bootstrap_gap_95pct'][0],0)

    def test_judge_failure_and_cross_version_comparisons_are_not_scores(self):
        rows=self.samples([.2,.25,.3],[.9,.95,1.])
        rows[0]['reports']['trajectory']=dict(status='error',score=None)
        self.assertIsNone(composite(rows[0]['reports']))
        self.assertFalse(assess(rows)['stop'])
        rows[0]['task_sha256']='other-task'
        with self.assertRaises(ValueError): assess(rows)


class EnvironmentTests(unittest.TestCase):
    def test_input_corruption_detected_without_modifying_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('broken.xlsx','original_build.py','inputs.json'):
                (root/name).write_text('original')
            baseline=snapshot(root)
            with patch('verifiers.env.execute',return_value=(0,'ok','')),patch('verifiers.env.shutil.which',return_value='/bin/true'):
                self.assertEqual(verify(root,baseline,rebuild=False)['score'],1.)
                (root/'inputs.json').write_text('tampered')
                self.assertEqual(verify(root,baseline,rebuild=False)['score'],0.)
            self.assertEqual((root/'original_build.py').read_text(),'original')

    @unittest.skipUnless(importlib.util.find_spec('rewardkit'),'rewardkit dependency required')
    def test_reader_confines_tools_to_evidence_root(self):
        from verifiers.reader_backend import tool
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'evidence'; root.mkdir()
            outside=Path(tmp)/'gold.json'; outside.write_text('hidden labels')
            with self.assertRaises(ValueError): tool(root,'read_file',{'path':'../gold.json'})
            (root/'link').symlink_to(outside)
            with self.assertRaises(ValueError): tool(root,'read_file',{'path':'link'})


class IterationTests(unittest.TestCase):
    def test_every_iteration_includes_fresh_hy4_and_gpt_and_retests_changed_task(self):
        """Protocol unit test with simulated executions, never a claimed real rollout."""
        from verifiers.iterate import run
        from verifiers.common import digest
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); task=root/'source-task'
            (task/'tests/verifiers').mkdir(parents=True)
            (task/'instruction.md').write_text('Read inputs.\n\nDeliver `/app/repaired.xlsx` immutable contract.')
            write(task/'tests/verifiers/trajectory_rubric.json',read(DEFAULT_RUBRIC))
            args=Namespace(task=task,output_dir=root/'iteration',image='unit-fixture',minimum_gap=.2,
                rollouts_per_model=3,max_turns=400,max_seconds=1800,concurrency=5,judge_timeout=300,
                resume=False,prepare_only=False,max_iterations=2,prior_evidence=[])
            observed=[]
            def evaluate(task,folder,model,*unused):
                index=int(task.parent.name.split('-')[-1])
                observed.append((index,model,digest(task/'instruction.md')))
                packet=folder/'verification/trajectory/evidence'; packet.mkdir(parents=True)
                (packet/'trajectory.txt').write_text('Simulated visible evidence, protocol unit fixture only.')
                value=.85 if index==1 else (.2 if model=='hy4' else .95)
                return dict(model=model,termination='completed',execution_validated=True,run_dir=str(folder),
                    task_sha256=digest(task/'instruction.md'),rubric_sha256=digest(task/'tests/verifiers/trajectory_rubric.json'),
                    reports={'artifact':dict(status='scored',score=value),'env':dict(status='scored',score=1.),
                             'trajectory':dict(status='scored',score=value,coverage=1.,criteria=[])})
            async def refine(rubric,feedback,cases,out,*unused):
                self.assertTrue(any(c['id'].startswith('observation-') for c in cases))
                self.assertFalse(any(c.get('split')=='holdout' for c in cases))
                proposal=deepcopy(rubric); proposal['version']+=1
                return proposal
            async def optimize(task,packets,out,**unused):
                self.assertEqual(len(packets),6)
                out.mkdir(parents=True)
                p=out/'instruction.md'; p.write_text('Clearer framing.\n'+(task/'instruction.md').read_text())
                return p
            def judge(*unused,**kwargs):
                return dict(status='insufficient_evidence',criteria=[])
            with patch('verifiers.iterate.evaluate',side_effect=evaluate),patch('verifiers.iterate.refine',side_effect=refine),\
                 patch('verifiers.iterate.optimize',side_effect=optimize),patch('verifiers.iterate.grade',side_effect=judge):
                state=run(args)
            self.assertEqual(state['status'],'criterion_met')
            self.assertEqual(len(observed),12)
            for number in (1,2):
                for model in ('hy4','gpt-6.1-sol'):
                    self.assertEqual(sum(n==number and m==model for n,m,_ in observed),3)
            self.assertNotEqual({h for n,_,h in observed if n==1},{h for n,_,h in observed if n==2})


if __name__=='__main__':
    unittest.main()
