# =============================================================================
# COMPLETE PROCESS DISCOVERY MODEL EVALUATION PIPELINE
# Evaluates: Alpha Miner, Split Miner, Heuristic Miner, Inductive Miner
# Metrics: Fitness, Precision, Generalization, Simplicity
# =============================================================================

import pm4py
import time
from collections import defaultdict, deque

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def show_progress(current, total, start_time, prefix='Progress'):
    percent = 100 * current / total
    elapsed = time.time() - start_time
    eta = (elapsed / (current + 1)) * (total - current - 1) if current > 0 else 0
    bar_length = 30
    filled = int(bar_length * current // total)
    bar = '█' * filled + '-' * (bar_length - filled)
    print(f'\r{prefix}: [{bar}] {percent:5.1f}% | {current:,}/{total:,} traces | ETA: {eta:.0f}s', end='', flush=True)
    if current == total - 1:
        print()

def load_xes_log(file_path):
    return pm4py.read_xes(file_path)

def extract_traces(df, case_id_col='case:concept:name', activity_col='concept:name'):
    if case_id_col not in df.columns:
        case_id_col = [c for c in df.columns if 'case' in c.lower()][0]
    if activity_col not in df.columns:
        activity_col = [c for c in df.columns if 'name' in c.lower() or 'activity' in c.lower()][0]
    grouped = df.groupby(case_id_col)[activity_col].apply(list)
    return grouped.tolist(), case_id_col, activity_col

def get_unique_activities(df, activity_col='concept:name'):
    if activity_col not in df.columns:
        activity_col = [c for c in df.columns if 'name' in c.lower() or 'activity' in c.lower()][0]
    return set(df[activity_col].unique())

def load_pnml(path):
    return pm4py.read_pnml(path)

def prepare_net_cache(net):
    trans_map = {}
    trans_inputs = {}
    trans_outputs = {}
    silent_trans_io = {}
    
    for t in net.transitions:
        inputs = [arc.source for arc in net.arcs if arc.target == t and arc.source in net.places]
        outputs = [arc.target for arc in net.arcs if arc.source == t and arc.target in net.places]
        
        if t.label:
            trans_map[t.label] = t
            trans_inputs[t.label] = inputs
            trans_outputs[t.label] = outputs
        else:
            silent_trans_io[t] = {'inputs': inputs, 'outputs': outputs}
    
    all_trans_inputs = {}
    for t in net.transitions:
        all_trans_inputs[t] = [arc.source for arc in net.arcs 
                               if arc.target == t and arc.source in net.places]
    
    return trans_map, trans_inputs, trans_outputs, all_trans_inputs, silent_trans_io

def precompute_silent_paths(net_cache):
    trans_map, trans_inputs, trans_outputs, all_trans_inputs, silent_trans_io = net_cache
    
    all_places = set()
    for t, io in silent_trans_io.items():
        for p in io['inputs']:
            all_places.add(p)
        for p in io['outputs']:
            all_places.add(p)
    
    for label, inputs in trans_inputs.items():
        for p in inputs:
            all_places.add(p)
        for p in trans_outputs[label]:
            all_places.add(p)
    
    places_shortest_path_by_hidden = {}
    
    for source_place in all_places:
        reachable = {}
        queue = deque([(source_place, [])])
        visited_places = set()
        visited_transitions = set()
        
        while queue:
            current_place, chain = queue.popleft()
            
            if current_place in visited_places:
                continue
            visited_places.add(current_place)
            
            if chain:
                reachable[current_place] = chain
            
            for t, io in silent_trans_io.items():
                if t in visited_transitions:
                    continue
                
                if current_place in io['inputs']:
                    new_chain = chain + [(t, io)]
                    visited_transitions.add(t)
                    
                    for out in io['outputs']:
                        if out not in visited_places:
                            queue.append((out, new_chain))
        
        places_shortest_path_by_hidden[source_place] = reachable
    
    return places_shortest_path_by_hidden

def fire_needed_silent_transitions(activity, marking, net_cache, places_shortest_path_by_hidden):
    trans_map, trans_inputs, trans_outputs, all_trans_inputs, silent_trans_io = net_cache
    
    if activity not in trans_map:
        return
    
    target_inputs = trans_inputs[activity]
    
    for target_place in target_inputs:
        if marking.get(target_place, 0) > 0:
            continue
        
        places_with_tokens = [p for p, count in marking.items() if count > 0]
        best_chain = None
        
        for source_place in places_with_tokens:
            reachable = places_shortest_path_by_hidden.get(source_place, {})
            if target_place in reachable:
                best_chain = reachable[target_place]
                break
        
        if best_chain is not None:
            for t, io in best_chain:
                inputs, outputs = io['inputs'], io['outputs']
                can_fire = len(inputs) == 0 or all(marking.get(p, 0) > 0 for p in inputs)
                
                if can_fire:
                    for p in inputs:
                        marking[p] = marking.get(p, 0) - 1
                    for p in outputs:
                        marking[p] = marking.get(p, 0) + 1

def calculate_fitness(traces, net, initial_marking, net_cache, places_shortest_path_by_hidden):
    trans_map, trans_inputs, trans_outputs, all_trans_inputs, silent_trans_io = net_cache
    
    total_consumed, total_produced, total_missing, total_remaining = 0, 0, 0, 0
    num_traces = len(traces)
    start_time = time.time()
    
    for i, trace in enumerate(traces):
        marking = {p: c for p, c in initial_marking.items()}
        
        for activity in trace:
            if activity not in trans_map:
                total_missing += 1
                continue
            
            inputs = trans_inputs[activity]
            outputs = trans_outputs[activity]
            
            fire_needed_silent_transitions(activity, marking, net_cache, places_shortest_path_by_hidden)
            
            for p in inputs:
                if marking.get(p, 0) <= 0:
                    marking[p] = 1
                    total_missing += 1
            
            for p in inputs:
                marking[p] = marking.get(p, 0) - 1
                total_consumed += 1
            
            for p in outputs:
                marking[p] = marking.get(p, 0) + 1
                total_produced += 1
        
        total_remaining += sum(max(0, v) for v in marking.values())
        
        if i % max(1, num_traces // 20) == 0:
            show_progress(i, num_traces, start_time, 'Fitness')
    
    fitness_consumed = 1 - (total_missing / total_consumed) if total_consumed > 0 else 0
    fitness_produced = 1 - (total_remaining / total_produced) if total_produced > 0 else 0
    fitness = 0.5 * fitness_consumed + 0.5 * fitness_produced
    
    return max(0, min(1, fitness))

def calculate_precision(traces, net, initial_marking, net_cache, places_shortest_path_by_hidden):
    trans_map, trans_inputs, trans_outputs, all_trans_inputs, silent_trans_io = net_cache
    
    total_AT, total_EE = 0, 0
    num_traces = len(traces)
    start_time = time.time()
    
    for i, trace in enumerate(traces):
        marking = {p: c for p, c in initial_marking.items()}
        
        for pos in range(len(trace)):
            actual = trace[pos]
            
            fire_needed_silent_transitions(actual, marking, net_cache, places_shortest_path_by_hidden)
            
            enabled = []
            for t in net.transitions:
                if t.label is None:
                    continue
                inputs = all_trans_inputs[t]
                if len(inputs) == 0 or all(marking.get(p, 0) > 0 for p in inputs):
                    enabled.append(t.label)
            
            allowed_tasks = len(enabled)
            total_AT += allowed_tasks
            
            if actual in enabled:
                total_EE += allowed_tasks - 1
            else:
                total_EE += allowed_tasks
            
            if actual in trans_map:
                inputs = trans_inputs[actual]
                outputs = trans_outputs[actual]
                for p in inputs:
                    if marking.get(p, 0) <= 0:
                        marking[p] = 1
                for p in inputs:
                    marking[p] = marking.get(p, 0) - 1
                for p in outputs:
                    marking[p] = marking.get(p, 0) + 1
        
        if i % max(1, num_traces // 20) == 0:
            show_progress(i, num_traces, start_time, 'Precision')
    
    precision = 1 - (total_EE / total_AT) if total_AT > 0 else 1.0
    return max(0, min(1, precision))

def compute_generalization(traces, net, initial_marking, net_cache, places_shortest_path_by_hidden):
    """
    Calculate generalization score based on transition firing frequency.
    CORRECTED FORMULA: sqrt(1/n) instead of 1/n
    """
    trans_map, trans_inputs, trans_outputs, all_trans_inputs, silent_trans_io = net_cache
    
    firing_counts = {label: 0 for label in trans_map.keys()}
    
    for trace in traces:
        marking = {p: c for p, c in initial_marking.items()}
        
        for activity in trace:
            if activity in trans_map:
                fire_needed_silent_transitions(activity, marking, net_cache, places_shortest_path_by_hidden)
                
                for p in trans_inputs[activity]:
                    if marking.get(p, 0) <= 0:
                        marking[p] = 1
                for p in trans_inputs[activity]:
                    marking[p] = marking.get(p, 0) - 1
                for p in trans_outputs[activity]:
                    marking[p] = marking.get(p, 0) + 1
                
                firing_counts[activity] += 1
    
    # CORRECTED FORMULA: sqrt(1/n) for each transition
    sum_inverse_sqrt = sum((1 / max(1, c)) ** 0.5 for c in firing_counts.values())
    avg_inverse_sqrt = sum_inverse_sqrt / len(firing_counts) if firing_counts else 0
    generalization = 1 - avg_inverse_sqrt
    
    return max(0, min(1, generalization)), firing_counts

def compute_simplicity(net):
    degrees = []
    for t in net.transitions:
        k_in = sum(1 for arc in net.arcs if arc.target == t and arc.source in net.places)
        k_out = sum(1 for arc in net.arcs if arc.source == t and arc.target in net.places)
        degrees.append(k_in + k_out)
    
    mean_degree = sum(degrees) / len(degrees) if degrees else 0
    simplicity = 1.0 / (1.0 + max(mean_degree - 2.0, 0))
    return simplicity, mean_degree, degrees

# =============================================================================
# EVALUATE ONE MODEL
# =============================================================================

def evaluate_model(traces, pnml_path, model_name):
    print(f"\n{'='*70}")
    print(f"EVALUATING: {model_name}")
    print(f"File: {pnml_path}")
    print('='*70)
    
    try:
        net, init_marking, final_marking = load_pnml(pnml_path)
        net_cache = prepare_net_cache(net)
        
        print("  Precomputing silent paths...", end=' ', flush=True)
        start_precomp = time.time()
        places_shortest_path_by_hidden = precompute_silent_paths(net_cache)
        print(f"({time.time()-start_precomp:.2f}s)")
        
        results = {'name': model_name, 'status': '✓'}
        
        # Fitness
        print("  Computing Fitness...", end=' ', flush=True)
        start = time.time()
        results['fitness'] = calculate_fitness(traces, net, init_marking, net_cache, places_shortest_path_by_hidden)
        print(f"{results['fitness']:.4f} ({time.time()-start:.1f}s)")
        
        # Precision
        print("  Computing Precision...", end=' ', flush=True)
        start = time.time()
        results['precision'] = calculate_precision(traces, net, init_marking, net_cache, places_shortest_path_by_hidden)
        print(f"{results['precision']:.4f} ({time.time()-start:.1f}s)")
        
        # Generalization
        print("  Computing Generalization...", end=' ')
        start = time.time()
        results['generalization'], _ = compute_generalization(traces, net, init_marking, net_cache, places_shortest_path_by_hidden)
        print(f"{results['generalization']:.4f} ({time.time()-start:.1f}s)")
        
        # Simplicity
        print("  Computing Simplicity...", end=' ')
        start = time.time()
        results['simplicity'], results['mean_degree'], _ = compute_simplicity(net)
        print(f"{results['simplicity']:.4f} ({time.time()-start:.1f}s)")
        
        # Model stats
        results['transitions'] = len(net.transitions)
        results['places'] = len(net.places)
        results['arcs'] = len(net.arcs)
        
        return results
        
    except Exception as e:
        print(f"ERROR: {e}")
        return {'name': model_name, 'status': '✗', 'error': str(e)}

# =============================================================================
# DISPLAY RESULTS TABLES
# =============================================================================

def display_results(all_results):
    print("\n" + "="*70)
    print("EVALUATION RESULTS SUMMARY")
    print("="*70)
    
    # Main Comparison Table
    print(f"\n{'Model':<20} {'Fitness':>8} {'Precision':>10} {'General.':>9} {'Simple':>7} {'Status':>7}")
    print("-"*70)
    
    best_scores = {'fitness': 0, 'precision': 0, 'generalization': 0, 'simplicity': 0}
    for r in all_results:
        if r['status'] == '✓':
            print(f"{r['name']:<20} {r['fitness']:>8.4f} {r['precision']:>10.4f} {r['generalization']:>9.4f} {r['simplicity']:>7.4f} {'✓':>7}")
            for metric in ['fitness', 'precision', 'generalization', 'simplicity']:
                if r[metric] > best_scores[metric]:
                    best_scores[metric] = r[metric]
        else:
            print(f"{r['name']:<20} {'N/A':>8} {'N/A':>10} {'N/A':>9} {'N/A':>7} {'✗':>7}")
    
    print("-"*70)
    
    # Best Model Per Metric
    print(f"\n🏆 BEST MODEL PER METRIC:")
    print("-"*70)
    for r in all_results:
        if r['status'] == '✓':
            markers = []
            if r['fitness'] == best_scores['fitness']: markers.append('Fitness')
            if r['precision'] == best_scores['precision']: markers.append('Precision')
            if r['generalization'] == best_scores['generalization']: markers.append('Generalization')
            if r['simplicity'] == best_scores['simplicity']: markers.append('Simplicity')
            if markers:
                print(f"  {r['name']:<18} : {', '.join(markers)}")
    
    # Model Statistics Table
    print(f"\n📊 MODEL STATISTICS:")
    print("-"*70)
    print(f"{'Model':<20} {'Transitions':>12} {'Places':>9} {'Arcs':>9} {'Mean Deg.':>10}")
    print("-"*70)
    for r in all_results:
        if r['status'] == '✓':
            print(f"{r['name']:<20} {r['transitions']:>12} {r['places']:>9} {r['arcs']:>9} {r['mean_degree']:>10.2f}")
    
    # Overall Ranking (Average Score)
    print(f"\n🏅 OVERALL RANKING (Average of 4 Metrics):")
    print("-"*70)
    ranked = []
    for r in all_results:
        if r['status'] == '✓':
            avg = (r['fitness'] + r['precision'] + r['generalization'] + r['simplicity']) / 4
            ranked.append((r['name'], avg))
    
    ranked.sort(key=lambda x: x[1], reverse=True)
    for rank, (name, score) in enumerate(ranked, 1):
        medal = '🥇' if rank == 1 else '🥈' if rank == 2 else '🥉' if rank == 3 else '  '
        print(f"  {medal} {rank}. {name:<18} : {score:.4f}")
    
    print("="*70)

# =============================================================================
# EXECUTION
# =============================================================================

# UPDATE THESE PATHS TO YOUR ACTUAL FILES
LOG_PATH = '../alpha_miner/BPI_Challenge_2019.xes'

MODELS = {
    'Alpha Miner':     'alpha_miner.pnml',
    'Split Miner':     'split_miner.pnml',
    'Heuristic Miner': 'heuristic_miner.pnml',
    'Inductive Miner': 'inductive_miner.pnml'
}

print("="*70)
print("PROCESS DISCOVERY MODEL EVALUATION PIPELINE")
print("="*70)

# Load event log
print("\nLoading event log...")
event_log = load_xes_log(LOG_PATH)
traces, case_col, activity_col = extract_traces(event_log)
unique_activities = get_unique_activities(event_log)

print(f"✓ Event Log Loaded: {len(traces):,} traces, {len(unique_activities)} unique activities")
print(f"✓ Models to evaluate: {len(MODELS)}")
print("="*70)

# Evaluate all models
all_results = []
for model_name, pnml_path in MODELS.items():
    result = evaluate_model(traces, pnml_path, model_name)
    all_results.append(result)

# Display comparison tables
display_results(all_results)

# Optional: Save to CSV
save_csv = input("\nSave results to CSV? (y/n): ").strip().lower()
if save_csv == 'y':
    import pandas as pd
    df = pd.DataFrame(all_results)
    df.to_csv('model_evaluation_results.csv', index=False)
    print("✓ Results saved to 'model_evaluation_results.csv'")
