"""Frozen, configurable stopping policy for fresh paired model evaluations."""
import math
import random
import statistics

POLICY = dict(min_rollouts_per_model=3,minimum_gap=.20,minimum_artifact_gap=.10,
    minimum_pooled_variance=.02,minimum_gpt_artifact_mean=.80,
    minimum_trajectory_coverage=.70,bootstrap_samples=3000,bootstrap_seed=20261202,
    score_weights={'artifact':.60,'env':.10,'trajectory':.30},
    variance_definition='Population variance of all hy4 and GPT rollout scores for the same task/rubric version; not within-model variance')


def composite(reports,policy=POLICY):
    for axis in policy['score_weights']:
        report = reports.get(axis,{})
        if report.get('status')!='scored' or not isinstance(report.get('score'),(int,float)):
            return None
        if not math.isfinite(report['score']) or not 0<=report['score']<=1:
            return None
    if reports['trajectory'].get('coverage',0)<policy['minimum_trajectory_coverage']:
        return None
    return sum(reports[axis]['score']*weight for axis,weight in policy['score_weights'].items())


def assess(runs,policy=POLICY):
    versions={(r.get('task_sha256'),r.get('rubric_sha256')) for r in runs}
    if len(versions)!=1 or any(not a or not b for a,b in versions):
        raise ValueError('Compare only one frozen task/rubric version')
    grouped={name:[] for name in ('hy4','gpt-6.1-sol')}
    artifacts={name:[] for name in grouped}
    for run in runs:
        score=composite(run.get('reports',{}),policy)
        if score is not None and run.get('execution_validated') is True and run['model'] in grouped and run.get('termination') in ('completed','turn_limit','time_limit'):
            grouped[run['model']].append(score)
            artifacts[run['model']].append(run['reports']['artifact']['score'])
    result=dict(stop=False,valid_counts={k:len(v) for k,v in grouped.items()},policy=policy)
    if any(len(v)<policy['min_rollouts_per_model'] for v in grouped.values()):
        result['reason']='Insufficient complete, valid rollouts; infrastructure failures and unknown judgments do not count as zero'
        return result
    h,g=grouped['hy4'],grouped['gpt-6.1-sol']
    gap=statistics.mean(g)-statistics.mean(h)
    artifact_gap=statistics.mean(artifacts['gpt-6.1-sol'])-statistics.mean(artifacts['hy4'])
    rng=random.Random(policy['bootstrap_seed'])
    boot=sorted(statistics.mean(rng.choices(g,k=len(g)))-statistics.mean(rng.choices(h,k=len(h)))
                for _ in range(policy['bootstrap_samples']))
    lower,upper=boot[int(len(boot)*.025)],boot[min(len(boot)-1,int(len(boot)*.975))]
    variance=statistics.pvariance(h+g)
    result.update(means={k:statistics.mean(v) for k,v in grouped.items()},
        scores=grouped,mean_gap=gap,artifact_mean_gap=artifact_gap,
        pooled_variance=variance,within_model_variance={k:statistics.pvariance(v) for k,v in grouped.items()},
        bootstrap_gap_95pct=[lower,upper],
        uncertainty='Small-sample bootstrap interval is descriptive evidence, not a formal significance guarantee')
    result['stop']=(gap>=policy['minimum_gap'] and artifact_gap>=policy['minimum_artifact_gap']
        and variance>=policy['minimum_pooled_variance'] and lower>0
        and statistics.mean(artifacts['gpt-6.1-sol'])>=policy['minimum_gpt_artifact_mean'])
    result['reason']='Predeclared discrimination criteria met' if result['stop'] else 'Discrimination criteria not yet met'
    return result
