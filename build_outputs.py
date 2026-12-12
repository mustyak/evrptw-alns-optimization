"""Single source of truth for reproducible benchmarks, charts and route tables.
Default mode verifies the archived best ALNS route from supplied project and post-optimizes charging.
Optional --mode solve independently runs ALNS; outputs are NEVER hardcoded to preset benchmark targets.
"""
from pathlib import Path
import json, csv, argparse, math, random, sys
import config
from models import ProblemInstance, FeasibilityChecker
import benchmarks
import alns_operators
from ga_valid import solve_ga_feasible
from alns_solver import ALNSSolver

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--mode',choices=('archived','solve'),default='archived')
    ap.add_argument('--iterations',type=int,default=150)
    ap.add_argument('--output-dir',default='output')
    args=ap.parse_args()
    out=Path(args.output_dir); out.mkdir(parents=True,exist_ok=True)
    inst=ProblemInstance.load_default(); checker=FeasibilityChecker(inst)
    methods=[]
    def add(name, routes, fuel, provenance, details=None):
        ev=checker.validate_solution(routes,is_diesel=fuel,record_steps=True)
        d={'method':name,'technology':'dizel' if fuel else 'elektrikli','provenance':provenance,
            'is_feasible':ev['is_feasible'],'num_vehicles':ev['num_vehicles'],'customer_count':ev['visited_customers_count'],
            'total_distance_km':ev['total_distance_km'],'total_energy_kwh':0 if fuel else ev['total_energy_consumed_kwh'],
            'total_recharged_kwh':0 if fuel else ev['total_energy_recharged_kwh'],
            'total_station_visits':0 if fuel else ev['total_station_visits'],
            'total_co2_kg':ev['total_co2_emissions_kg'],'total_cost_tl':ev['total_cost_tl'],
            'tw_compliance_pct':ev['tw_compliance_rate_pct'],'tw_violation_count':ev['tw_violation_count'],
            'soc_violation_kwh':ev['soc_violation_kwh'],'capacity_violation_kg':ev['cap_violation_kg'],
            'missing_customers':ev['missing_customers'],'duplicate_customer_count':ev['duplicate_customers_count'],
            'routes':routes,'details':details or {}}
        methods.append(d)
        return ev
    diesel=benchmarks.solve_diesel_vrp(inst,checker)
    add('Dizel Clarke-Wright + 2-opt',diesel['routes'],True,'Kodla yeniden çözüldü')
    nearest=benchmarks.solve_eta_nearest(inst,checker)
    add('Elektrikli Nearest Neighbor',nearest['routes'],False,'Kodla yeniden çözüldü')
    ga_routes,ga_ev,ga_meta=solve_ga_feasible(inst,checker)
    add('Elektrikli GA (sabit rota üyeliği)',ga_routes,False,'NN tabanlı uygulanabilir GA; üyelik sabit',ga_meta)
    if args.mode=='archived':
        stored=json.loads(Path(__file__).with_name('archived_alns_routes.json').read_text(encoding='utf8'))
        routes=stored['routes']
        raw=checker.validate_solution(routes)
        if not raw['is_feasible']:
            raise ValueError('Arşiv ALNS rotaları geçerli değil')
        best=[alns_operators.optimize_route_charging(r,checker) for r in routes]
        if not checker.validate_solution(best)['is_feasible']: raise ValueError('Şarj sadeleştirmesi geçerli değil')
        details={'original_archived_cost_tl':raw['total_cost_tl'],'original_station_visits':raw['total_station_visits'],
                 'archived_run_iterations':stored['original_reported_iterations'], 'postprocess':'remove redundant charging stations when feasible'}
        alns_val=add('Elektrikli hibrit ALNS + şarj sadeleştirme',best,False,'Sağlanan arşiv rotaları yeniden doğrulandı ve iyileştirildi',details)
    else:
        solver=ALNSSolver(inst,checker,seed=42)
        result=solver.solve(initial_routes=nearest['routes'],max_iterations=args.iterations,target_vehicles=6,verbose=True)
        best=result['best_routes']; alns_val=add('Elektrikli hibrit ALNS + şarj sadeleştirme',best,False,'Rastgele tohum=42 ile yeniden çalıştırıldı',{
           'iterations':args.iterations,'operator_stats':result['operator_stats'], 'iteration_history':result['iteration_history']})
    assert alns_val['is_feasible'] and alns_val['num_vehicles']==6,'ALNS çözümü 6 araçta geçerli olmalı'
    assert abs(sum(inst.nodes[i].demand_kg for i in inst.customer_ids)-8670.0)<0.00001
    assert sum(len([i for i in r if i in inst.customer_ids]) for r in best)==65
    base=methods[0]
    for m in methods:
        m['cost_savings_vs_diesel_pct']=round(100*(base['total_cost_tl']-m['total_cost_tl'])/base['total_cost_tl'],2) if m['is_feasible'] else None
        m['co2_savings_vs_diesel_pct']=round(100*(base['total_co2_kg']-m['total_co2_kg'])/base['total_co2_kg'],2) if m['is_feasible'] else None
    route_details=[]
    for no,r in enumerate(best,1):
        v=checker.evaluate_route(r,record_steps=True)
        route_details.append({'vehicle':no,'customers':len([n for n in r if n in inst.customer_ids]),
          'payload_kg':v.total_demand_kg,'util_pct':round(v.total_demand_kg/1500*100,2),
          'distance_km':v.total_distance_km,'energy_kwh':v.total_energy_consumed_kwh,
          'charged_kwh':v.total_energy_recharged_kwh,'charge_stations':[n for n in r if n in inst.station_ids],
          'min_arrival_soc_kwh':min(step.arrival_soc_kwh for step in v.step_logs),'route_nodes':r,
          'tw_violations':v.tw_violation_count,'return_time_min':v.total_time_min})
    final={'dataset':{'provenance':'Sentetik, seed=42, Haversine x 1.55, sabit 42 km/s ortalama, gerçek yol ağı değildir',
         'customers':len(inst.customer_ids),'stations':len(inst.station_ids),'demand_kg':8670,
         'battery_kwh':80,'min_soc_kwh':12,'capacity_kg':1500,'shift_minutes':690},
         'mode':args.mode,'algorithms':methods,'alns_routes':route_details,'lower_bound_vehicles':math.ceil(8670/1500),
         'limitations':['Çalışma sentetik bir test örneğidir; sahada gözlenmiş tasarruf değildir',
                        'Karbon vergisi ve enerji tarifesi senaryo varsayımıdır',
                        'Küresel maliyet optimumluğu veya eşit arama bütçesi iddia edilmez',
                        'GA karşılaştırıcısı müşteri-araç atamasını sabit tutmaktadır',
                        'Şarj dolum süresi sabit 120 kW kabulüne dayalıdır, kuyruk ve güç düşüşü modellenmez']}
    (out/'verified_results.json').write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding='utf8')
    with (out/'benchmark.csv').open('w',encoding='utf-8-sig',newline='') as f:
        dw=csv.DictWriter(f,fieldnames=['method','is_feasible','num_vehicles','total_distance_km','total_energy_kwh','total_station_visits','total_co2_kg','total_cost_tl','cost_savings_vs_diesel_pct','co2_savings_vs_diesel_pct','tw_compliance_pct']);dw.writeheader();dw.writerows([{k:v.get(k) for k in dw.fieldnames} for v in methods])
    with (out/'routes.csv').open('w',encoding='utf-8-sig',newline='') as f:
        keys=['vehicle','customers','payload_kg','util_pct','distance_km','energy_kwh','charged_kwh','charge_stations','min_arrival_soc_kwh','route_nodes','tw_violations','return_time_min']; w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(route_details)
    write_figures(out,final,inst,checker)
    print('Verified output:',(out/'verified_results.json').resolve())
    for x in methods: print(f"{x['method']}: feasible={x['is_feasible']}, n={x['num_vehicles']}, cost={x['total_cost_tl']}, CO2={x['total_co2_kg']}")

def write_figures(out, final, inst, checker):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    algorithms=final['algorithms']; names=['Diesel CW','EV Nearest','EV GA','EV ALNS']
    costs=[a['total_cost_tl'] for a in algorithms]; co2=[a['total_co2_kg'] for a in algorithms]
    fig,ax=plt.subplots(figsize=(11,5.2)); bars=ax.bar(names,costs);ax.set_ylabel('Daily operating cost (TL)');ax.set_title('Cost comparison — identical synthetic instance')
    for b,val in zip(bars,costs): ax.text(b.get_x()+b.get_width()/2,val+120,f'{val:,.0f}',ha='center',fontsize=10)
    fig.tight_layout();fig.savefig(out/'cost_comparison.png',dpi=170);plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,5)); bars=ax.bar(names,co2);ax.set_ylabel('kg CO2e / day');ax.set_title('Operational emissions comparison (scenario factors)')
    for b,val in zip(bars,co2): ax.text(b.get_x()+b.get_width()/2,val+3,f'{val:.1f}',ha='center',fontsize=10)
    fig.tight_layout();fig.savefig(out/'emissions_comparison.png',dpi=170);plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,5.5))
    for r in final['alns_routes']:
        xx=[];yy=[]
        for nid in r['route_nodes']:
            node=inst.nodes[nid];xx.append(node.lon);yy.append(node.lat)
        ax.plot(xx,yy,marker='o',markersize=3,linewidth=1.35,label=f"Vehicle {r['vehicle']} ({r['customers']} customers)")
    ax.scatter([inst.nodes[0].lon],[inst.nodes[0].lat],s=100,c='black',marker='s',label='Depot',zorder=5)
    for nid in inst.station_ids:
        n=inst.nodes[nid]
        ax.scatter(n.lon,n.lat,s=65,marker='^',c='tab:red' if nid==70 else 'gray',zorder=5)
    ax.set_title('Six EV routes — geographic schematic (not road geometry)');ax.set_xlabel('Longitude (°E)');ax.set_ylabel('Latitude (°N)');ax.legend(loc='lower left',fontsize=8,ncol=2)
    fig.tight_layout();fig.savefig(out/'route_schematic.png',dpi=180);plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,5));
    for idx,r in enumerate(final['alns_routes']):
        ev=checker.evaluate_route(r['route_nodes'],record_steps=True)
        x=[z.cum_distance_km for z in ev.step_logs]; y=[100*z.departure_soc_kwh/80 for z in ev.step_logs]
        ax.plot(x,y,marker='.',markersize=3,label=f"EV {idx+1}")
    ax.axhline(15,linestyle='--',color='red',label='15% safety limit');ax.set_xlabel('Cumulative route distance (km)');ax.set_ylabel('Battery SoC at departure (%)');ax.set_title('Verified battery levels after each stop');ax.legend(ncol=4,fontsize=8)
    fig.tight_layout();fig.savefig(out/'soc_profile.png',dpi=180);plt.close(fig)

if __name__=='__main__': main()
