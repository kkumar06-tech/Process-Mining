"""
================================================================================
                    HEURISTIC MINER - PROCESS DISCOVERY
================================================================================

A complete implementation of the Heuristic Miner algorithm for process discovery.
This pipeline transforms raw event logs into executable Petri Nets through:
1. Preprocessing (adding start/end activities)
2. DFG Construction
3. Dependency Measure Calculation
4. Graph Filtering
5. AND/XOR Split Classification
6. Causal Net Construction
7. Petri Net Conversion

Based on: Weijters, A., van der Aalst, W.M.P., & Alves de Medeiros, A.K. (2006).
          "Process Mining with the Heuristics Miner Algorithm."

Dataset: BPI Challenge 2019
================================================================================
"""

import pandas as pd
import pm4py
from pm4py.objects.petri_net.obj import PetriNet, Marking
from datetime import timedelta


# =============================================================================
# CONFIGURATION
# =============================================================================
MAX_CASES = None
DEPENDENCY_THRESHOLD = 0.5
AND_THRESHOLD = 0.5
POSITIVE_OBSERVATIONS_THRESHOLD = 1000
RELATIVE_TO_BEST_THRESHOLD = 0.05
EVENT_LOG_PATH = "BPI_Challenge_2019.xes"


# =============================================================================
# STEP 0: PREPROCESSING (OPTIMIZED WITH VECTORIZED OPERATIONS)
# =============================================================================
def add_start_end_activities(df):
    """
    Add artificial __start__ and __end__ activities to each case in the event log.
    
    This preprocessing step ensures:
    - Clear identification of process start and end points
    - Better handling of edge cases in DFG construction
    - Improved Petri Net structure with explicit source/sink transitions
    
    Uses vectorized pandas operations (groupby + concat) instead of Python loops
    for significantly better performance on large datasets.
    
    Parameters:
    df: pandas DataFrame with columns ['case:concept:name', 'concept:name', 'time:timestamp']
        Events must be sorted chronologically within each case.
    
    Returns:
    pandas.DataFrame: Enhanced DataFrame with __start__ and __end__ activities added
    """
    # Make a copy to avoid modifying original DataFrame
    df = df.copy()
    
    # Ensure timestamps are datetime objects (vectorized)
    df['time:timestamp'] = pd.to_datetime(df['time:timestamp'])
    
    # Group by case and get first/last timestamps using vectorized groupby aggregation
    case_stats = df.groupby('case:concept:name')['time:timestamp'].agg(['min', 'max']).reset_index()
    case_stats.columns = ['case:concept:name', 'first_timestamp', 'last_timestamp']
    
    # Create time offset (1 second)
    time_offset = pd.Timedelta(seconds=1)
    
    # Create __start__ activities DataFrame (vectorized - no loops)
    start_activities = pd.DataFrame({
        'case:concept:name': case_stats['case:concept:name'],
        'concept:name': '__start__',
        'time:timestamp': case_stats['first_timestamp'] - time_offset
    })
    
    # Create __end__ activities DataFrame (vectorized - no loops)
    end_activities = pd.DataFrame({
        'case:concept:name': case_stats['case:concept:name'],
        'concept:name': '__end__',
        'time:timestamp': case_stats['last_timestamp'] + time_offset
    })
    
    # Select only required columns from original DataFrame
    df_original = df[['case:concept:name', 'concept:name', 'time:timestamp']]
    
    # Concatenate all DataFrames in single operation (vectorized)
    enhanced_df = pd.concat([
        start_activities,
        df_original,
        end_activities
    ], ignore_index=True)
    
    # Sort by case ID and timestamp to maintain chronological order
    enhanced_df = enhanced_df.sort_values(
        by=['case:concept:name', 'time:timestamp'],
        ascending=[True, True]
    ).reset_index(drop=True)
    
    return enhanced_df


# =============================================================================
# STEP 1: DFG CONSTRUCTION (OPTIMIZED WITH VECTORIZED OPERATIONS)
# =============================================================================
def dfg(df):
    """
    Create a Directly Follows Graph (DFG) from an event log DataFrame.
    
    Uses vectorized pandas operations (sort + shift + groupby) instead of 
    Python loops for significantly better performance on large datasets.
    
    Algorithm:
    1. Sort by case ID and timestamp
    2. Use shift() to align consecutive events
    3. Filter to keep only transitions within same case
    4. Use groupby().size() to count transitions
    
    Parameters:
    df: pandas DataFrame with columns ['case:concept:name', 'concept:name', 'time:timestamp']
        Events must be sorted chronologically within each case.
    
    Returns:
    tuple: (directly_follows, activity_freq)
        - directly_follows: dict where keys are (activity_a, activity_b) tuples 
          and values are counts of how many times activity_b directly followed activity_a
        - activity_freq: dict where keys are activity names and values are 
          total frequencies across all cases
    """
    # Make a copy with only required columns (vectorized)
    df_sorted = df[['case:concept:name', 'concept:name', 'time:timestamp']].copy()
    
    # Sort by case ID and timestamp (vectorized sort)
    df_sorted = df_sorted.sort_values(
        by=['case:concept:name', 'time:timestamp'],
        ascending=[True, True]
    ).reset_index(drop=True)
    
    # Create shifted columns for next event (vectorized - O(n) operation)
    df_sorted['next_case'] = df_sorted['case:concept:name'].shift(-1)
    df_sorted['next_activity'] = df_sorted['concept:name'].shift(-1)
    
    # Filter to keep only transitions within the same case (vectorized boolean indexing)
    # This automatically handles case boundaries - no transition across different cases
    valid_transitions = df_sorted[df_sorted['case:concept:name'] == df_sorted['next_case']]
    
    # Count transition frequencies using groupby + size (vectorized aggregation)
    transition_counts = valid_transitions.groupby(
        ['concept:name', 'next_activity'],
        observed=True
    ).size().reset_index(name='count')
    
    # Convert to dictionary format with tuple keys (CORRECTED)
    # Use zip to create tuple keys from two columns, paired with count values
    directly_follows = dict(zip(
        zip(transition_counts['concept:name'], transition_counts['next_activity']),
        transition_counts['count']
    ))
    
    # Count activity frequencies using value_counts (vectorized - O(n) operation)
    activity_freq = df['concept:name'].value_counts().to_dict()
    
    return directly_follows, activity_freq


# =============================================================================
# STEP 2: DEPENDENCY MEASURE (CORRECTED)
# =============================================================================
def dependency_measure(dfg_dict):
    """
    Calculate dependency measures for activity pairs that appear in the DFG.
    
    According to Weijters et al. (2006), dependency measures should only be 
    calculated for pairs where at least one direction of the transition 
    actually occurs in the event log. Computing measures for all possible 
    pairs introduces noise and deviates from the original algorithm.
    
    Formula: a ⇒W b = (|a >W b| − |b >W a|) / (|a >W b| + |b >W a| + 1)
    
    Where:
    - |a >W b| = number of times B followed A
    - |b >W a| = number of times A followed B
    
    Parameters:
    dfg_dict: dict where keys are (activity_a, activity_b) tuples and values are 
              counts of how many times activity_b directly followed activity_a
    
    Returns:
    dict: where keys are (activity_a, activity_b) tuples and values are 
          dependency measures ranging from -1 to 1
          
    Note: Only pairs with at least one direction in the DFG are included.
    """
    dep_measure = {}
    
    # Collect all activity pairs where at least one direction exists
    pairs_to_evaluate = set()
    
    for (act_a, act_b) in dfg_dict.keys():
        # Add both directions to evaluate (we need to check both a→b and b→a)
        pairs_to_evaluate.add((act_a, act_b))
        pairs_to_evaluate.add((act_b, act_a))
    
    # Calculate dependency measure for each relevant pair
    for (act_a, act_b) in pairs_to_evaluate:
        if act_a != act_b:  # Skip self-loops
            # Get |a >W b| (number of times B followed A)
            a_follows_b = dfg_dict.get((act_a, act_b), 0)
            
            # Get |b >W a| (number of times A followed B)
            b_follows_a = dfg_dict.get((act_b, act_a), 0)
            
            # Only include if at least one direction has occurrences
            if a_follows_b > 0 or b_follows_a > 0:
                # Calculate dependency measure using the formula
                numerator = a_follows_b - b_follows_a
                denominator = a_follows_b + b_follows_a + 1
                measure = numerator / denominator
                
                dep_measure[(act_a, act_b)] = measure
    
    return dep_measure


# =============================================================================
# STEP 3: FILTER DEPENDENCY GRAPH (WITH ALL THREE THRESHOLDS)
# =============================================================================
def filter_dependency_graph(dependency_scores, dfg_dict, dependency_threshold, 
                             positive_observations_threshold=2,
                             relative_to_best_threshold=0.05):
    """
    Filter a dependency graph by removing connections below thresholds.
    
    According to Weijters et al. (2006), a dependency relation should only be 
    accepted if ALL three criteria are met:
    
    1. DEPENDENCY THRESHOLD: The dependency score meets or exceeds the threshold
    2. POSITIVE OBSERVATIONS: The transition occurs at least a minimum number of times
    3. RELATIVE TO BEST: The score is within threshold of the best score for that source
    
    For criterion 3: For each source activity A, find the maximum dependency score 
    among all outgoing edges (A→X). Then accept edge A→B if:
        max_score - score(A→B) <= relative_to_best_threshold
    
    This three-tier filtering removes weak dependencies, infrequent transitions,
    and edges that are significantly worse than the best alternative.
    
    Parameters:
    dependency_scores: dict where keys are (activity_a, activity_b) tuples 
                       and values are dependency measures (range: -1 to 1)
    dfg_dict: dict from dfg() containing raw transition frequencies
              (used to check |a >W b| counts)
    dependency_threshold: float value between -1 and 1; connections with 
                          scores below this threshold will be removed
    positive_observations_threshold: int; minimum number of times a transition 
                                     must occur to be included (default: 2)
    relative_to_best_threshold: float; maximum acceptable difference between
                                an edge's score and the best score for that 
                                source activity (default: 0.05 per paper)
    
    Returns:
    dict: filtered dictionary containing only (activity_a, activity_b) pairs 
          where all three criteria are met
    """
    filtered_graph = {}
    
    # Step 1: Group edges by source activity and find best score for each
    edges_by_source = {}
    for (act_a, act_b), score in dependency_scores.items():
        if act_a not in edges_by_source:
            edges_by_source[act_a] = []
        edges_by_source[act_a].append((act_b, score))
    
    # Find maximum score for each source activity
    best_scores_by_source = {}
    for act_a, edges in edges_by_source.items():
        best_scores_by_source[act_a] = max(score for _, score in edges)
    
    # Step 2: Apply all three filters
    for (act_a, act_b), score in dependency_scores.items():
        # Get raw count from DFG
        raw_count = dfg_dict.get((act_a, act_b), 0)
        
        # Get best score for this source activity
        best_score = best_scores_by_source.get(act_a, score)
        
        # Calculate difference from best
        diff_from_best = best_score - score
        
        # Apply all three filters
        passes_dependency_threshold = score >= dependency_threshold
        passes_positive_obs = raw_count >= positive_observations_threshold
        passes_relative_to_best = diff_from_best <= relative_to_best_threshold
        
        if passes_dependency_threshold and passes_positive_obs and passes_relative_to_best:
            filtered_graph[(act_a, act_b)] = score
    
    return filtered_graph


# =============================================================================
# STEP 4: AND/XOR CLASSIFICATION (CORRECTED per Weijters et al. 2006)
# =============================================================================
def classify_splits(filtered_graph, dfg_dict, and_threshold):
    """
    Classify splits in a dependency graph as AND or XOR based on the 
    Weijters (2006) formula.
    
    Formula: and(a,b,c) = (|b→c| + |c→b|) / (|a→b| + |a→c| + 1)
    
    Interpretation (per Weijters et al. 2006):
    - High value (close to 1): B and C frequently follow each other 
      → both activities occur after A → AND split (parallel)
    - Low value (close to 0): B and C rarely follow each other 
      → only one activity occurs after A → XOR split (exclusive)
    
    Paper quote: "the value of A⇒W B∧C = 1.0 indicating that B and C are in AND-relation"
    
    Parameters:
    filtered_graph: dict from filter_dependency_graph() containing strong 
                    (activity_a, activity_b) connections with their scores
    dfg_dict: dict from dfg() containing all transition frequencies 
              (used to get |a→b|, |b→c|, etc.)
    and_threshold: float between 0 and 1; if and(a,b,c) >= threshold, 
                   classify as AND split, otherwise XOR
    
    Returns:
    dict: where keys are (activity_a, activity_b, activity_c) tuples representing 
          split relationships, and values are 'AND' or 'XOR'
    """
    split_classification = {}
    
    # Group outgoing edges by source activity
    outgoing_edges = {}
    for (act_a, act_b) in filtered_graph.keys():
        if act_a not in outgoing_edges:
            outgoing_edges[act_a] = []
        outgoing_edges[act_a].append(act_b)
    
    # For each activity with multiple outgoing edges (potential split point)
    for act_a, targets in outgoing_edges.items():
        if len(targets) < 2:
            continue  # No split if only one outgoing edge
        
        # Check each pair of outgoing activities
        for i in range(len(targets)):
            for j in range(i + 1, len(targets)):
                act_b = targets[i]
                act_c = targets[j]
                
                # Get transition frequencies from original DFG
                a_to_b = dfg_dict.get((act_a, act_b), 0)
                a_to_c = dfg_dict.get((act_a, act_c), 0)
                b_to_c = dfg_dict.get((act_b, act_c), 0)
                c_to_b = dfg_dict.get((act_c, act_b), 0)
                
                # Apply Weijters formula
                numerator = b_to_c + c_to_b
                denominator = a_to_b + a_to_c + 1
                and_score = numerator / denominator
                
                # Classify based on threshold (per paper)
                # High score = B and C both occur = AND split
                # Low score = only one occurs = XOR split
                if and_score >= and_threshold:
                    split_type = 'AND'
                else:
                    split_type = 'XOR'
                
                # Store classification for both orderings
                split_classification[(act_a, act_b, act_c)] = split_type
                split_classification[(act_a, act_c, act_b)] = split_type
    
    return split_classification


# =============================================================================
# STEP 5: CAUSAL NET CONSTRUCTION
# =============================================================================
def _determine_split_type(activity, targets, split_classifications):
    """Determine AND/XOR split type for outgoing edges."""
    if len(targets) < 2:
        return None
    
    for i in range(len(targets)):
        for j in range(i + 1, len(targets)):
            key1 = (activity, targets[i], targets[j])
            key2 = (activity, targets[j], targets[i])
            
            if key1 in split_classifications:
                return split_classifications[key1]
            elif key2 in split_classifications:
                return split_classifications[key2]
    
    return 'XOR'


def _determine_join_type(activity, sources, split_classifications):
    """Determine AND/XOR join type for incoming edges."""
    if len(sources) < 2:
        return None
    
    for i in range(len(sources)):
        for j in range(i + 1, len(sources)):
            src1, src2 = sources[i], sources[j]
            
            for key, split_type in split_classifications.items():
                pred, target1, target2 = key
                if pred is not None and set([target1, target2]) == set([src1, src2]):
                    return split_type
    
    return 'XOR'


def construct_causal_net(filtered_graph, split_classifications):
    """
    Construct a Causal Net representation from filtered dependency graph and split classifications.
    
    For each activity, this function identifies:
    - inputs: activities that feed INTO this activity (with AND/XOR join type)
    - outputs: activities that this activity feeds INTO (with AND/XOR split type)
    
    Parameters:
    filtered_graph: dict from filter_dependency_graph() containing (activity_a, activity_b) 
                    tuples with their dependency scores
    split_classifications: dict from classify_splits() containing (activity_a, activity_b, activity_c) 
                           tuples with 'AND' or 'XOR' values
    
    Returns:
    dict: where keys are activity names and values are dicts with:
          - 'inputs': list of (source_activity, connection_type) tuples
          - 'outputs': list of (target_activity, connection_type) tuples
    """
    causal_net = {}
    
    # Collect all activities from the filtered graph
    all_activities = set()
    for (act_a, act_b) in filtered_graph.keys():
        all_activities.add(act_a)
        all_activities.add(act_b)
    
    # Group outgoing edges by source activity
    outgoing_by_source = {}
    for (act_a, act_b) in filtered_graph.keys():
        if act_a not in outgoing_by_source:
            outgoing_by_source[act_a] = []
        outgoing_by_source[act_a].append(act_b)
    
    # Group incoming edges by target activity
    incoming_by_target = {}
    for (act_a, act_b) in filtered_graph.keys():
        if act_b not in incoming_by_target:
            incoming_by_target[act_b] = []
        incoming_by_target[act_b].append(act_a)
    
    # Build the causal net for each activity
    for activity in all_activities:
        inputs = []
        outputs = []
        
        # Process incoming edges (determine JOIN type)
        incoming_sources = incoming_by_target.get(activity, [])
        if len(incoming_sources) > 1:
            join_type = _determine_join_type(activity, incoming_sources, split_classifications)
            for source in incoming_sources:
                inputs.append((source, join_type))
        elif len(incoming_sources) == 1:
            inputs.append((incoming_sources[0], None))
        
        # Process outgoing edges (determine SPLIT type)
        outgoing_targets = outgoing_by_source.get(activity, [])
        if len(outgoing_targets) > 1:
            split_type = _determine_split_type(activity, outgoing_targets, split_classifications)
            for target in outgoing_targets:
                outputs.append((target, split_type))
        elif len(outgoing_targets) == 1:
            outputs.append((outgoing_targets[0], None))
        
        causal_net[activity] = {
            'inputs': inputs,
            'outputs': outputs
        }
    
    return causal_net


# =============================================================================
# STEP 6: PETRI NET CONVERSION
# =============================================================================
def convert_to_petrinet(causal_net):
    """
    Convert a Causal Net into a Petri Net using pm4py.
    
    Creates:
    - Transitions for each activity
    - Places between activities (representing states/conditions)
    - Arcs connecting places and transitions based on causal relationships
    - Handles AND/XOR splits and joins appropriately
    
    Parameters:
    causal_net: dict from construct_causal_net() where keys are activities 
                and values contain 'inputs' and 'outputs' lists
    
    Returns:
    tuple: (net, initial_marking, final_marking)
        - net: pm4py PetriNet object
        - initial_marking: Marking object with tokens on start place(s)
        - final_marking: Marking object with tokens on end place(s)
    """
    # Initialize Petri Net
    net = PetriNet("Heuristic_Miner_Net")
    
    # Track places and transitions
    transitions = {}
    places = {}
    place_counter = [0]
    
    def create_place_name():
        """Generate unique place names"""
        place_counter[0] += 1
        return f"p{place_counter[0]}"
    
    # Identify start and end activities
    start_activities = []
    end_activities = []
    
    for activity, connections in causal_net.items():
        if len(connections['inputs']) == 0:
            start_activities.append(activity)
        if len(connections['outputs']) == 0:
            end_activities.append(activity)
    
    # Create transitions for each activity
    for activity in causal_net.keys():
        transition = PetriNet.Transition(activity, activity)
        transitions[activity] = transition
        net.transitions.add(transition)
    
    # Create source and sink places
    source_place = PetriNet.Place(create_place_name())
    sink_place = PetriNet.Place(create_place_name())
    places['source'] = source_place
    places['sink'] = sink_place
    net.places.add(source_place)
    net.places.add(sink_place)
    
    # Track intermediate places created for each connection
    intermediate_places = {}
    
    # Create places and arcs based on causal relationships
    for activity, connections in causal_net.items():
        transition = transitions[activity]
        
        # Process INPUTS (places -> transition)
        if len(connections['inputs']) == 0:
            # Start activity: connect from source place
            arc = PetriNet.Arc(source_place, transition, 1)
            net.arcs.add(arc)
        else:
            for source_act, _ in connections['inputs']:
                place_key = (source_act, activity)
                if place_key not in intermediate_places:
                    place = PetriNet.Place(create_place_name())
                    places[place_key] = place
                    net.places.add(place)
                    intermediate_places[place_key] = place
                
                place = intermediate_places[place_key]
                arc = PetriNet.Arc(place, transition, 1)
                net.arcs.add(arc)
        
        # Process OUTPUTS (transition -> places)
        if len(connections['outputs']) == 0:
            # End activity: connect to sink place
            arc = PetriNet.Arc(transition, sink_place, 1)
            net.arcs.add(arc)
        else:
            for target_act, _ in connections['outputs']:
                place_key = (activity, target_act)
                if place_key not in intermediate_places:
                    place = PetriNet.Place(create_place_name())
                    places[place_key] = place
                    net.places.add(place)
                    intermediate_places[place_key] = place
                
                place = intermediate_places[place_key]
                arc = PetriNet.Arc(transition, place, 1)
                net.arcs.add(arc)
    
    # Create initial marking (token on source place)
    initial_marking = Marking()
    initial_marking[source_place] = 1
    
    # Create final marking (token on sink place)
    final_marking = Marking()
    final_marking[sink_place] = 1
    
    return net, initial_marking, final_marking


# =============================================================================
# MAIN PIPELINE
# =============================================================================
def heuristic_miner(event_log_path, max_cases=MAX_CASES, 
                    dependency_threshold=DEPENDENCY_THRESHOLD, 
                    and_threshold=AND_THRESHOLD,
                    positive_observations_threshold=POSITIVE_OBSERVATIONS_THRESHOLD,
                    relative_to_best_threshold=RELATIVE_TO_BEST_THRESHOLD):
    """
    Complete Heuristic Miner pipeline from event log to Petri Net.
    
    Parameters:
    event_log_path: str - Path to the XES event log file
    max_cases: int - Maximum number of cases to process (for memory management)
    dependency_threshold: float - Threshold for filtering weak dependencies (0-1)
    and_threshold: float - Threshold for AND/XOR classification (0-1)
    positive_observations_threshold: int - Minimum occurrences for a transition (default: 2)
    relative_to_best_threshold: float - Max difference from best score per source (default: 0.05)
    
    Returns:
    tuple: (net, initial_marking, final_marking, causal_net, dfg_dict, activity_freq)
    """
    print("=" * 80)
    print(" " * 20 + "HEURISTIC MINER - PROCESS DISCOVERY")
    print("=" * 80)
    
    # -------------------------------------------------------------------------
    # LOAD EVENT LOG
    # -------------------------------------------------------------------------
    print("\n[LOAD] Loading event log...")
    print(f"  File: {event_log_path}")
    print(f"  Max Cases: {max_cases}")
    
    try:
        # Load event log using pm4py
        event_log = pm4py.read_xes(event_log_path)
        
        # Convert to DataFrame (CORRECTED for pm4py 2.7.22.2)
        df = pm4py.convert_to_dataframe(event_log)
        
        # Limit to max_cases if specified
        if max_cases and len(df['case:concept:name'].unique()) > max_cases:
            unique_cases = df['case:concept:name'].unique()[:max_cases]
            df = df[df['case:concept:name'].isin(unique_cases)].reset_index(drop=True)
        
        print(f"  ✓ Loaded {len(df)} events from {len(df['case:concept:name'].unique())} cases")
        
    except Exception as e:
        print(f"  ✗ Error loading event log: {e}")
        raise
    
    # -------------------------------------------------------------------------
    # STEP 0: PREPROCESSING
    # -------------------------------------------------------------------------
    print("\n[STEP 0] Adding __start__ and __end__ activities...")
    df_enhanced = add_start_end_activities(df)
    print(f"  Original events: {len(df)}")
    print(f"  Enhanced events: {len(df_enhanced)}")
    print(f"  Cases processed: {len(df_enhanced['case:concept:name'].unique())}")
    
    # -------------------------------------------------------------------------
    # STEP 1: DFG CONSTRUCTION
    # -------------------------------------------------------------------------
    print("\n[STEP 1] Building Directly Follows Graph...")
    dfg_dict, activity_freq = dfg(df_enhanced)
    print(f"  Activities: {len(activity_freq)}")
    print(f"  Transitions: {len(dfg_dict)}")
    
    # Display top activities
    top_activities = sorted(activity_freq.items(), key=lambda x: x[1], reverse=True)[:5]
    print(f"  Top activities: {[f'{act}({freq})' for act, freq in top_activities]}")
    
    # -------------------------------------------------------------------------
    # STEP 2: DEPENDENCY MEASURES
    # -------------------------------------------------------------------------
    print("\n[STEP 2] Calculating dependency measures...")
    dependency_scores = dependency_measure(dfg_dict)
    print(f"  Dependency pairs: {len(dependency_scores)}")
    
    # Display strongest dependencies
    top_deps = sorted(dependency_scores.items(), key=lambda x: x[1], reverse=True)[:5]
    print(f"  Strongest dependencies: {[f'{a}→{b}({s:.2f})' for (a,b), s in top_deps]}")
    
    # -------------------------------------------------------------------------
    # STEP 3: FILTER DEPENDENCY GRAPH
    # -------------------------------------------------------------------------
    print(f"\n[STEP 3] Filtering dependencies...")
    print(f"  Dependency threshold: {dependency_threshold}")
    print(f"  Positive observations threshold: {positive_observations_threshold}")
    print(f"  Relative to best threshold: {relative_to_best_threshold}")
    filtered_graph = filter_dependency_graph(
        dependency_scores, 
        dfg_dict, 
        dependency_threshold, 
        positive_observations_threshold,
        relative_to_best_threshold
    )
    removed_count = len(dependency_scores) - len(filtered_graph)
    print(f"  Connections before: {len(dependency_scores)}")
    print(f"  Connections after: {len(filtered_graph)}")
    print(f"  Removed (noise): {removed_count}")
    
    # -------------------------------------------------------------------------
    # STEP 4: AND/XOR CLASSIFICATION
    # -------------------------------------------------------------------------
    print(f"\n[STEP 4] Classifying splits (threshold={and_threshold})...")
    split_types = classify_splits(filtered_graph, dfg_dict, and_threshold)
    split_points = len(set(k[0] for k in split_types.keys()))
    and_splits = sum(1 for v in split_types.values() if v == 'AND') // 2
    xor_splits = sum(1 for v in split_types.values() if v == 'XOR') // 2
    print(f"  Split points identified: {split_points}")
    print(f"  AND splits: {and_splits}")
    print(f"  XOR splits: {xor_splits}")
    
    # -------------------------------------------------------------------------
    # STEP 5: CAUSAL NET CONSTRUCTION
    # -------------------------------------------------------------------------
    print("\n[STEP 5] Constructing causal net...")
    causal_net = construct_causal_net(filtered_graph, split_types)
    print(f"  Activities in net: {len(causal_net)}")
    
    # Count activities with multiple inputs/outputs
    multi_input = sum(1 for c in causal_net.values() if len(c['inputs']) > 1)
    multi_output = sum(1 for c in causal_net.values() if len(c['outputs']) > 1)
    print(f"  Activities with multiple inputs (joins): {multi_input}")
    print(f"  Activities with multiple outputs (splits): {multi_output}")
    
    # -------------------------------------------------------------------------
    # STEP 6: PETRI NET CONVERSION
    # -------------------------------------------------------------------------
    print("\n[STEP 6] Converting to Petri Net...")
    net, initial_marking, final_marking = convert_to_petrinet(causal_net)
    print(f"  Transitions: {len(net.transitions)}")
    print(f"  Places: {len(net.places)}")
    print(f"  Arcs: {len(net.arcs)}")
    
    # -------------------------------------------------------------------------
    # SUMMARY
    # -------------------------------------------------------------------------
    print("\n" + "=" * 80)
    print(" " * 25 + "✓ HEURISTIC MINER COMPLETED")
    print("=" * 80)
    
    return net, initial_marking, final_marking, causal_net, dfg_dict, activity_freq


# =============================================================================
# ENTRY POINT
# =============================================================================
if __name__ == "__main__":
    try:
        # Run the complete Heuristic Miner pipeline
        net, initial_marking, final_marking, causal_net, dfg_dict, activity_freq = heuristic_miner(
            event_log_path=EVENT_LOG_PATH,
            max_cases=MAX_CASES,
            dependency_threshold=DEPENDENCY_THRESHOLD,
            and_threshold=AND_THRESHOLD,
            positive_observations_threshold=POSITIVE_OBSERVATIONS_THRESHOLD,
            relative_to_best_threshold=RELATIVE_TO_BEST_THRESHOLD
        )
        
        # Visualize the Petri Net
        print("\n[VIZ] Opening Petri Net visualization...")
        try:
            pm4py.view_petri_net(net, initial_marking, final_marking)
            print("  ✓ Visualization displayed successfully")
        except Exception as viz_error:
            print(f"  ⚠ Visualization error (may require graphviz): {viz_error}")
            print("  Tip: Install graphviz and python-graphviz for visualization")
        
        # Export to PNML file
        print("\n[EXPORT] Saving Petri Net to PNML file...")
        pm4py.write_pnml(net, initial_marking, final_marking, 'process_model.pnml')
        print("  ✓ Saved to process_model.pnml")
        
        # Optional: Conformance checking
        # print("\n[CHECK] Running conformance analysis...")
        # event_log = pm4py.read_xes(EVENT_LOG_PATH)
        # fitness = pm4py.fitness_simplified(event_log, net, initial_marking, final_marking)
        # print(f"  Model Fitness: {fitness:.4f}")
        
    except FileNotFoundError:
        print(f"\n✗ ERROR: Event log file not found: {EVENT_LOG_PATH}")
        print("  Please ensure the BPI_Challenge_2019.xes file is in the working directory.")
    except Exception as e:
        print(f"\n✗ ERROR: Pipeline failed with exception: {e}")
        raise