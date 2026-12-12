"""Feasibility-aware genetic benchmark restricted to fixed NN customer-to-route allocation.
Reproducible intra-route OX crossover, inversion/swap mutation and elitist selection.
A deliberately restricted baseline; *not* a general fleet-size optimizing GA.
"""
import random
import config
from models import build_nearest_neighbor_solution
from alns_operators import optimize_route_charging

def _ox(a,b,rng):
    if len(a)<3: return a[:]
    i,j=sorted(rng.sample(range(len(a)),2)); picked=a[i:j]
    other=[x for x in b if x not in picked]
    child=[None]*len(a); child[i:j]=picked; it=iter(other)
    return [next(it) if x is None else x for x in child]

def solve_ga_feasible(inst, checker, seed=42, population_size=18, generations=24):
    rng=random.Random(seed+101)
    source=build_nearest_neighbor_solution(inst,checker)
    groups=[[n for n in route if n in inst.customer_ids] for route in source]
    def decode(chrom):
        return [optimize_route_charging([0]+g+[0],checker) for g in chrom]
    def evaluate(chrom):
        routes=decode(chrom); v=checker.validate_solution(routes)
        return (v['total_cost_tl'] if v['is_feasible'] else v['penalized_objective']+100000.0),chrom,routes,v
    def mutant(chrom):
        child=[g[:] for g in chrom]
        for _ in range(rng.choice([1,1,2,2,3])):
            idx=rng.randrange(len(child)); group=child[idx]
            if len(group)<2: continue
            a,b=sorted(rng.sample(range(len(group)),2))
            if rng.random()<0.5: group[a],group[b]=group[b],group[a]
            else: group[a:b+1]=list(reversed(group[a:b+1]))
        return child
    pop=[evaluate(groups)]
    while len(pop)<population_size: pop.append(evaluate(mutant(groups)))
    for _ in range(generations):
        pop.sort(key=lambda x:x[0]); nxt=pop[:2]
        while len(nxt)<population_size:
            def tour(): return min(rng.sample(pop,3),key=lambda z:z[0])
            p1=tour()[1]; p2=tour()[1]
            cross=[_ox(a,b,rng) for a,b in zip(p1,p2)]
            if rng.random()<0.85: cross=mutant(cross)
            nxt.append(evaluate(cross))
        pop=nxt
    winner=min(pop,key=lambda z:z[0]); return winner[2],winner[3], {'seed':seed,'population':population_size,'generations':generations,'restriction':'fixed NN route assignment; intra-route OX'}
