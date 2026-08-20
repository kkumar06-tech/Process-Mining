import pm4py
from collections import defaultdict

LOG_PATH = "BPI_Challenge_2019.xes"


def load_log(log_path: str) -> pm4py.EventLog:
    """Load XES event log."""
    return pm4py.read_xes(log_path)


def sample_log(log: pm4py.EventLog, n_traces: int) -> pm4py.EventLog:
    """Sample first n traces from log."""
    return log[:n_traces]


def extract_activities(log: pm4py.EventLog) -> set:
    """Extract all unique activities from the log."""
    return set(log['concept:name'].dropna().unique())


def find_initial_activities(log: pm4py.EventLog) -> set:
    """Find all initial (starting) activities in the log."""
    first_events = log.groupby('case:concept:name')['concept:name'].first()
    return set(first_events.dropna().unique())


def find_final_activities(log: pm4py.EventLog) -> set:
    """Find all final (ending) activities in the log."""
    last_events = log.groupby('case:concept:name')['concept:name'].last()
    return set(last_events.dropna().unique())


def extract_directly_follows(log: pm4py.EventLog) -> dict:
    """Extract directly-follows relations using pandas operations."""
    df = log.sort_values(['case:concept:name', 'time:timestamp'])
    
    df['next_activity'] = df.groupby('case:concept:name')['concept:name'].shift(-1)
    
    pairs = df[['concept:name', 'next_activity']].dropna()
    pairs = pairs[pairs['next_activity'].notna()]
    
    directly_follows = pairs.groupby(['concept:name', 'next_activity']).size()
    
    return {tuple(key): int(count) for key, count in directly_follows.items()}


def build_footprint_matrix(log: pm4py.EventLog) -> tuple[set, dict]:
    """Build the footprint matrix for the Alpha Miner algorithm."""
    activities = extract_activities(log)
    directly_follows = extract_directly_follows(log)
    
    footprint = {}
    
    for a in activities:
        footprint[a] = {}
        for b in activities:
            a_follows_b = (a, b) in directly_follows
            b_follows_a = (b, a) in directly_follows
            
            if a == b:
                footprint[a][b] = '#'
            elif a_follows_b and not b_follows_a:
                footprint[a][b] = '->'
            elif a_follows_b and b_follows_a:
                footprint[a][b] = '||'
            else:
                footprint[a][b] = '#'
    
    return activities, footprint


def print_footprint_matrix(activities: set, footprint: dict) -> None:
    """Print the footprint matrix in a readable format."""
    sorted_activities = sorted(activities)
    
    print("\n     ", end="")
    for b in sorted_activities:
        print(f"{b:>8}", end="")
    print()
    
    for a in sorted_activities:
        print(f"{a:>6} ", end="")
        for b in sorted_activities:
            print(f"{footprint[a][b]:>8}", end="")
        print()


def _all_unrelated(activity_set: set, footprint: dict) -> bool:
    """Check if all activities in a set are unrelated (#) to each other."""
    activity_list = list(activity_set)
    for i in range(len(activity_list)):
        for j in range(i + 1, len(activity_list)):
            a1, a2 = activity_list[i], activity_list[j]
            if footprint[a1][a2] != '#':
                return False
    return True


def _all_causal(A: set, B: set, footprint: dict) -> bool:
    """Check if every activity in A causally precedes every activity in B."""
    for a in A:
        for b in B:
            if footprint[a][b] != '->':
                return False
    return True


def _is_valid_pair(A: set, B: set, footprint: dict) -> bool:
    """Check if (A, B) forms a valid causal pattern."""
    if not A or not B:
        return False
    if not _all_causal(A, B, footprint):
        return False
    if not _all_unrelated(A, footprint):
        return False
    if not _all_unrelated(B, footprint):
        return False
    return True


def find_causal_patterns(activities: set, footprint: dict) -> list[tuple[set, set]]:
    """Find all causal patterns (A, B) for Petri net places using growth-based approach."""
    activity_list = list(activities)
    
    def grow_pattern(A: frozenset, B: frozenset) -> tuple[frozenset, frozenset]:
        """Grow A and B maximally from seed sets."""
        A = set(A)
        B = set(B)
        
        changed = True
        while changed:
            changed = False
            
            new_A_candidates = []
            for x in activity_list:
                if x in A or x in B:
                    continue
                can_add = True
                for b in B:
                    if footprint[x][b] != '->':
                        can_add = False
                        break
                if can_add:
                    for a in A:
                        if footprint[x][a] != '#':
                            can_add = False
                            break
                if can_add:
                    new_A_candidates.append(x)
            
            if new_A_candidates:
                A.add(new_A_candidates[0])
                changed = True
                continue
            
            new_B_candidates = []
            for y in activity_list:
                if y in A or y in B:
                    continue
                can_add = True
                for a in A:
                    if footprint[a][y] != '->':
                        can_add = False
                        break
                if can_add:
                    for b in B:
                        if footprint[y][b] != '#':
                            can_add = False
                            break
                if can_add:
                    new_B_candidates.append(y)
            
            if new_B_candidates:
                B.add(new_B_candidates[0])
                changed = True
        
        return (frozenset(A), frozenset(B))
    
    raw_patterns = set()
    
    for a in activity_list:
        for b in activity_list:
            if footprint[a][b] == '->':
                grown_A, grown_B = grow_pattern(frozenset([a]), frozenset([b]))
                raw_patterns.add((grown_A, grown_B))
    
    patterns = list(raw_patterns)
    
    final_patterns = []
    for i, (A1, B1) in enumerate(patterns):
        is_subset = False
        for j, (A2, B2) in enumerate(patterns):
            if i != j:
                if A1 <= A2 and B1 <= B2:
                    is_subset = True
                    break
        if not is_subset:
            final_patterns.append((set(A1), set(B1)))
    
    return final_patterns


def build_petrinet(initials: set, finals: set, patterns: list[tuple[set, set]]) -> dict:
    """Build Petri net from discovered process structure."""
    places = {'i', 'o'}
    transitions = set()
    flow = []
    
    all_activities = set()
    for A, B in patterns:
        all_activities.update(A)
        all_activities.update(B)
    all_activities.update(initials)
    all_activities.update(finals)
    transitions = all_activities
    
    for i, (A, B) in enumerate(patterns):
        place_name = f'p{i+1}'
        places.add(place_name)
        
        for a in A:
            flow.append((a, place_name))
        
        for b in B:
            flow.append((place_name, b))
    
    for init in initials:
        flow.append(('i', init))
    
    for final in finals:
        flow.append((final, 'o'))
    
    return {
        'places': places,
        'transitions': transitions,
        'flow': flow
    }


def _dict_to_petrinet(petri_net_dict: dict) -> tuple:
    """Convert Petri net dict to pm4py PetriNet object with markings."""
    from pm4py.objects.petri_net.obj import PetriNet
    from collections import defaultdict
    
    net = PetriNet(name="AlphaMiner_Net")
    
    place_map = {}
    transition_map = {}
    
    for place_name in petri_net_dict['places']:
        place_map[place_name] = PetriNet.Place(name=place_name)
        net.places.add(place_map[place_name])
    
    for trans_name in petri_net_dict['transitions']:
        transition_map[trans_name] = PetriNet.Transition(name=trans_name, label=trans_name)
        net.transitions.add(transition_map[trans_name])
    
    for source, target in petri_net_dict['flow']:
        src_node = place_map.get(source) or transition_map.get(source)
        tgt_node = place_map.get(target) or transition_map.get(target)
        
        if src_node and tgt_node:
            arc = PetriNet.Arc(src_node, tgt_node)
            net.arcs.add(arc)
    
    initial_marking = defaultdict(int)
    final_marking = defaultdict(int)
    
    initial_marking[place_map['i']] = 1
    final_marking[place_map['o']] = 1
    
    return net, initial_marking, final_marking


def export_to_pnml(petri_net_dict: dict, output_path: str = "output.pnml") -> None:
    """Export Petri net dict to PNML format using pm4py.
    
    Args:
        petri_net_dict: Dict with 'places', 'transitions', and 'flow' keys
        output_path: Path for the output .pnml file
    """
    net, initial_marking, final_marking = _dict_to_petrinet(petri_net_dict)
    pm4py.write_pnml(net, initial_marking, final_marking, output_path)
    print(f"Petri net exported to {output_path}")


def export_to_image(petri_net_dict: dict, output_path: str = "output.png") -> None:
    """Export Petri net dict to image using pm4py visualization.
    
    Args:
        petri_net_dict: Dict with 'places', 'transitions', and 'flow' keys
        output_path: Path for the output image file (.png, .svg, .pdf, etc.)
    """
    from pm4py.visualization.petri_net import visualizer
    
    net, initial_marking, final_marking = _dict_to_petrinet(petri_net_dict)
    
    gviz = visualizer.apply(net, initial_marking, final_marking)
    visualizer.save(gviz, output_path)
    print(f"Petri net visualization exported to {output_path}")


def export_to_bpmn(petri_net_dict: dict, output_path: str = "output.bpmn") -> None:
    """Export Petri net dict to BPMN format using pm4py.
    
    Args:
        petri_net_dict: Dict with 'places', 'transitions', and 'flow' keys
        output_path: Path for the output .bpmn file
    """
    from pm4py import convert_to_bpmn, write_bpmn
    
    net, initial_marking, final_marking = _dict_to_petrinet(petri_net_dict)
    
    bpmn_model = convert_to_bpmn(net, initial_marking, final_marking)
    write_bpmn(bpmn_model, output_path)
    print(f"BPMN model exported to {output_path}")


if __name__ == "__main__":
    print(f"Loading log from {LOG_PATH}...")
    log = load_log(LOG_PATH)
    print(f"Log loaded: {len(log)} traces")
    
    activities = extract_activities(log)
    print(f"\nFound {len(activities)} unique activities:")
    print(sorted(activities))
    
    initial_activities = find_initial_activities(log)
    print(f"\nInitial activities: {sorted(initial_activities)}")
    
    final_activities = find_final_activities(log)
    print(f"Final activities: {sorted(final_activities)}")
    
    print("\nBuilding footprint matrix...")
    activities, footprint = build_footprint_matrix(log)
    
    print("\nDirectly-follows relations found:", len(extract_directly_follows(log)))
    
    print("\nCausal patterns found:", len(find_causal_patterns(activities, footprint)))
    patterns = find_causal_patterns(activities, footprint)
    for i, (A, B) in enumerate(patterns[:10]):
        print(f"  Pattern {i+1}: {sorted(A)} -> {sorted(B)}")
    
    print(f"\nBuilding Petri net...")
    petrinet = build_petrinet(initial_activities, final_activities, patterns)
    
    print(f"\n=== Petri Net ===")
    print(f"Places: {len(petrinet['places'])}")
    print(f"Transitions: {len(petrinet['transitions'])}")
    print(f"Flow arcs: {len(petrinet['flow'])}")
    print(f"\nPlaces: {sorted(petrinet['places'])}")
    print(f"Transitions: {sorted(petrinet['transitions'])}")
    print(f"\nFlow arcs:")
    for arc in petrinet['flow'][:20]:
        print(f"  {arc[0]} -> {arc[1]}")
    if len(petrinet['flow']) > 20:
        print(f"  ... and {len(petrinet['flow']) - 20} more")
    
    export_to_pnml(petrinet, "discovered_net.pnml")
    export_to_image(petrinet, "discovered_net.png")
    export_to_bpmn(petrinet, "discovered_net.bpmn")
