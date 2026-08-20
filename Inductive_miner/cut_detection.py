from typing import Dict, Set, Tuple, Optional
from collections import deque


def find_cut(
        dfg: Dict[str, Set[str]],
        activities: Set[str]
) -> Optional[Tuple[str, Set[str], Set[str]]]:
    """
    Find a valid cut in the Directly-Follows Graph (DFG) for Inductive Miner.

    Implements strict formal definitions for XOR, SEQUENCE, and PARALLEL cuts.
    Priority order: XOR > SEQUENCE > PARALLEL > None.

    CRITICAL RULES:
    - NO cycles allowed (returns None immediately).
    - NO heuristic splitting (sorting/index-based partitioning forbidden).
    - Cuts must be structurally justified by reachability.
    - Recursion-safe: preserves internal parallelism (e.g., Diamond structures).

    Args:
        dfg: Directly-Follows Graph {activity: set of directly-following activities}
        activities: Set of all activities in the current scope

    Returns:
        ("XOR", setA, setB), ("SEQUENCE", setA, setB), ("PARALLEL", setA, setB), or None
    """

    if not activities or len(activities) < 2:
        return None

    # Normalize DFG: ensure all activities have an entry and only include relevant edges
    normalized_dfg: Dict[str, Set[str]] = {
        act: dfg.get(act, set()) & activities
        for act in activities
    }

    # =========================================================================
    # STEP 1: CYCLE CHECK (Mandatory Rule)
    # If ANY cycle exists, return None immediately.
    # Uses DFS 3-color method.
    # =========================================================================
    def has_cycle() -> bool:
        WHITE, GRAY, BLACK = 0, 1, 2
        color = {act: WHITE for act in activities}

        def dfs(node: str) -> bool:
            color[node] = GRAY
            for neighbor in normalized_dfg.get(node, set()):
                if neighbor not in activities:
                    continue
                if color[neighbor] == GRAY:
                    return True  # Back-edge found -> Cycle
                if color[neighbor] == WHITE:
                    if dfs(neighbor):
                        return True
            color[node] = BLACK
            return False

        for act in activities:
            if color[act] == WHITE:
                if dfs(act):
                    return True
        return False

    if has_cycle():
        return None

    # =========================================================================
    # STEP 2: COMPUTE FULL REACHABILITY (Transitive Closure)
    # Required for all subsequent cut checks.
    # =========================================================================
    def compute_reachability() -> Dict[str, Set[str]]:
        reachability: Dict[str, Set[str]] = {}
        for start_act in activities:
            visited: Set[str] = set()
            queue: deque = deque([start_act])
            while queue:
                curr = queue.popleft()
                if curr in visited:
                    continue
                visited.add(curr)
                for next_act in normalized_dfg.get(curr, set()):
                    if next_act not in visited:
                        queue.append(next_act)
            # Remove self from reachability
            reachability[start_act] = visited - {start_act}
        return reachability

    reachability = compute_reachability()

    # =========================================================================
    # STEP 3: XOR CUT (Highest Priority)
    # Condition: Undirected graph has >1 connected component.
    # =========================================================================
    def try_xor_cut() -> Optional[Tuple[str, Set[str], Set[str]]]:
        # Build undirected adjacency
        undirected: Dict[str, Set[str]] = {act: set() for act in activities}
        for act in activities:
            for follow in normalized_dfg.get(act, set()):
                undirected[act].add(follow)
                undirected[follow].add(act)

        visited: Set[str] = set()
        components: list = []

        for act in activities:
            if act not in visited:
                component: Set[str] = set()
                queue: deque = deque([act])
                while queue:
                    curr = queue.popleft()
                    if curr in visited:
                        continue
                    visited.add(curr)
                    component.add(curr)
                    for neighbor in undirected.get(curr, set()):
                        if neighbor not in visited:
                            queue.append(neighbor)
                if component:
                    components.append(component)

        if len(components) < 2:
            return None

        # Return first two components as XOR split
        # Sort for determinism (no heuristic grouping)
        sorted_components = sorted(components, key=lambda c: tuple(sorted(c)))
        return ("XOR", sorted_components[0], sorted_components[1])

    xor_result = try_xor_cut()
    if xor_result:
        return xor_result

    # =========================================================================
    # STEP 4: SEQUENCE CUT
    # Condition: Partition (A, B) where:
    # 1. A != empty, B != empty
    # 2. For ALL b in B, a in A: a NOT in reach[b] (No backflow)
    # 3. There exists at least one pair (a, b) such that b in reach[a] (Forward flow)
    # 4. A is causally closed (no partial dependencies violated by definition of reachability)
    #
    # STRATEGY: Identify "Sources" (nodes with no incoming reachability from others).
    # Build sets by expanding from sources until a valid cut point is found.
    # This avoids exponential combination checking while guaranteeing structural correctness.
    # =========================================================================
    def try_sequence_cut() -> Optional[Tuple[str, Set[str], Set[str]]]:
        n = len(activities)
        if n < 2:
            return None

        # Identify minimal elements (sources) - nodes that cannot be reached from any other node
        sources: Set[str] = set()
        for act in activities:
            can_be_reached = False
            for other in activities:
                if other != act and act in reachability.get(other, set()):
                    can_be_reached = True
                    break
            if not can_be_reached:
                sources.add(act)

        if not sources:
            # No sources implies cyclic dependency (should have been caught by cycle check)
            # or fully disconnected (caught by XOR).
            return None

        # Try to build a valid sequence cut starting from each source
        for start_source in sources:
            # Compute BFS distances from this source to establish causal layers
            distance: Dict[str, int] = {act: float('inf') for act in activities}
            distance[start_source] = 0
            queue: deque = deque([start_source])

            while queue:
                curr = queue.popleft()
                curr_dist = distance[curr]
                for next_act in normalized_dfg.get(curr, set()):
                    if next_act in activities:
                        new_dist = curr_dist + 1
                        if new_dist < distance.get(next_act, float('inf')):
                            distance[next_act] = new_dist
                            queue.append(next_act)

            max_dist = max(d for d in distance.values() if d != float('inf'))

            # Try cutting at different distance levels
            for k in range(max_dist + 1):
                set_a: Set[str] = {act for act in activities if distance.get(act, float('inf')) <= k}
                set_b: Set[str] = activities - set_a

                if not set_a or not set_b:
                    continue

                # Condition 1: NO BACKFLOW (For all b in B, a in A: a NOT in reach[b])
                backflow_exists = False
                for b in set_b:
                    for a in set_a:
                        if a in reachability.get(b, set()):
                            backflow_exists = True
                            break
                    if backflow_exists:
                        break

                if backflow_exists:
                    continue

                # Condition 2: AT LEAST ONE FORWARD FLOW
                forward_flow_exists = False
                for a in set_a:
                    for b in set_b:
                        if b in reachability.get(a, set()):
                            forward_flow_exists = True
                            break
                    if forward_flow_exists:
                        break

                if forward_flow_exists:
                    # Valid Sequence Cut Found
                    return ("SEQUENCE", set_a, set_b)

        return None

    seq_result = try_sequence_cut()
    if seq_result:
        return seq_result

    # =========================================================================
    # STEP 5: PARALLEL CUT
    # Condition: Partition (A, B) where:
    # 1. A != empty, B != empty
    # 2. For ALL a in A, b in B: b NOT in reach[a] AND a NOT in reach[b]
    # (No causal dependency in either direction)
    #
    # STRATEGY: Use Strongly Connected Components (SCCs) or independent clusters.
    # Since we already checked for global cycles, we look for independent sub-graphs
    # that have no reachability between them.
    # =========================================================================
    def try_parallel_cut() -> Optional[Tuple[str, Set[str], Set[str]]]:
        n = len(activities)
        if n < 2:
            return None

        # Strategy: Find nodes that are mutually unreachable.
        # We group nodes by their "source" roots. If two groups have no cross-reachability, they are parallel.

        # Identify sources again
        sources: Set[str] = set()
        for act in activities:
            can_be_reached = False
            for other in activities:
                if other != act and act in reachability.get(other, set()):
                    can_be_reached = True
                    break
            if not can_be_reached:
                sources.add(act)

        if len(sources) < 2:
            # If there's only one source, everything flows from it, so no parallel structure
            # unless the source itself splits into independent branches (handled by recursion later)
            # But for a cut at THIS level, we need two independent sets.
            return None

        # Try pairing sources to form independent sets
        source_list = sorted(list(sources))
        for i in range(len(source_list)):
            for j in range(i + 1, len(source_list)):
                src_a = source_list[i]
                src_b = source_list[j]

                # Build set A: All nodes reachable from src_a but NOT from src_b
                # Build set B: All nodes reachable from src_b but NOT from src_a
                # Nodes reachable from both? They are shared, so this split might not be valid.
                # Nodes reachable from neither? They are disconnected (XOR), handled earlier.

                reachable_from_a = reachability.get(src_a, set()) | {src_a}
                reachable_from_b = reachability.get(src_b, set()) | {src_b}

                # Check for intersection (shared descendants)
                intersection = reachable_from_a & reachable_from_b
                if intersection:
                    # If they share descendants, they are not independent parallel branches
                    # (unless the intersection is empty, which we check)
                    continue

                # Define sets based on exclusive reachability
                set_a = reachable_from_a
                set_b = reachable_from_b

                # Ensure they cover all activities? Not necessarily, but they must be non-empty
                # and disjoint. If there are nodes not in A or B, they are isolated (XOR).
                # Since we passed XOR check, all nodes should be connected.
                # If set_a and set_b don't cover all, it means some nodes are not reachable from these sources?
                # In a connected DAG, every node is reachable from some source.
                # If we pick two sources and their reachable sets are disjoint and cover everything, it's Parallel.

                if not set_a or not set_b:
                    continue

                union = set_a | set_b
                if union != activities:
                    # Some nodes are not covered by these two sources.
                    # Maybe there are more sources? Or the structure is more complex.
                    # Try to see if the uncovered nodes belong to one of the sets via other paths?
                    # For simplicity in IM, we look for a clean split.
                    continue

                # Verify no cross-reachability (already implied by construction if intersection is empty)
                # But double check:
                cross_reach = False
                for a in set_a:
                    for b in set_b:
                        if b in reachability.get(a, set()) or a in reachability.get(b, set()):
                            cross_reach = True
                            break
                    if cross_reach:
                        break

                if not cross_reach:
                    return ("PARALLEL", set_a, set_b)

        return None

    par_result = try_parallel_cut()
    if par_result:
        return par_result

    # No valid cut found
    return None


# --- Test Cases ---
if __name__ == "__main__":
    print("--- Inductive Miner Cut Detection Tests ---\n")

    # Test 1: A -> B -> C (Expected: SEQUENCE)
    dfg1 = {"A": {"B"}, "B": {"C"}, "C": set()}
    result1 = find_cut(dfg1, {"A", "B", "C"})
    print("Test 1: A -> B -> C")
    print(f"Result: {result1}")
    assert result1 and result1[0] == 'SEQUENCE', f"Failed Test 1: {result1}"
    print("PASS\n")

    # Test 2: A->B, C->D disconnected (Expected: XOR)
    dfg2 = {"A": {"B"}, "B": set(), "C": {"D"}, "D": set()}
    result2 = find_cut(dfg2, {"A", "B", "C", "D"})
    print("Test 2: A->B, C->D disconnected")
    print(f"Result: {result2}")
    assert result2 and result2[0] == 'XOR', f"Failed Test 2: {result2}"
    print("PASS\n")

    # Test 3: A <-> B cycle (Expected: None)
    dfg3 = {"A": {"B"}, "B": {"A"}}
    result3 = find_cut(dfg3, {"A", "B"})
    print("Test 3: A <-> B cycle")
    print(f"Result: {result3}")
    assert result3 is None, f"Failed Test 3: {result3}"
    print("PASS\n")

    # Test 4: Diamond (Start->A, Start->B, A->End, B->End)
    # Expected: SEQUENCE(Start | {A,B,End})
    dfg4 = {"Start": {"A", "B"}, "A": {"End"}, "B": {"End"}, "End": set()}
    result4 = find_cut(dfg4, {"Start", "A", "B", "End"})
    print("Test 4: Diamond (Start->A, Start->B, A->End, B->End)")
    print(f"Result: {result4}")
    assert result4 and result4[0] == 'SEQUENCE', f"Failed Test 4: {result4}"
    print("PASS\n")

    # Test 5: Pure Parallel (A, B) with no edges between them (but connected via external? No, that's XOR)
    # True parallel in IM usually requires a common start/end.
    # Let's test a case with two independent branches from a common start, but without end.
    # Start->A, Start->B. (A and B are leaves).
    # Sources: Start. Only 1 source. No Parallel cut possible at top level.
    # Correct behavior: Sequence(Start, {A,B}).
    dfg5 = {"Start": {"A", "B"}, "A": set(), "B": set()}
    result5 = find_cut(dfg5, {"Start", "A", "B"})
    print("Test 5: Start -> A, Start -> B")
    print(f"Result: {result5}")
    assert result5 and result5[0] == 'SEQUENCE', f"Failed Test 5: {result5}"
    print("PASS\n")

    print("--- All Tests Completed ---")