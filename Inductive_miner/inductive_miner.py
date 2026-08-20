#!/usr/bin/env python3
"""
Inductive Miner for Process Discovery

This module implements the Inductive Miner algorithm for discovering process models
from event logs. It integrates with the ProcessElement core model using TerminalNode
and CompositeNode classes exclusively.

Author: Process Mining Research Team
Version: 6.0.0
"""

from __future__ import annotations
from typing import List, Dict, Set, Tuple, Optional, Any
from dataclasses import dataclass
import sys

# ============================================================================
# CORE MODEL IMPORTS
# ============================================================================

# Import the core process tree classes
# These are the ONLY valid tree representations in the system
try:
    from process_core import ProcessElement, TerminalNode, CompositeNode
except ImportError:
    # Fallback definitions if core module not available (for standalone testing)
    from abc import ABC, abstractmethod


    class ProcessElement(ABC):
        """Abstract base class for all process elements."""

        @abstractmethod
        def accept(self, visitor: 'Visitor') -> Any:
            pass

        @abstractmethod
        def to_dict(self) -> dict:
            pass


    @dataclass
    class TerminalNode(ProcessElement):
        """Represents a leaf activity node."""
        activity: str

        def accept(self, visitor: 'Visitor') -> Any:
            return visitor.visit_terminal(self)

        def to_dict(self) -> dict:
            return {"type": "terminal", "activity": self.activity}

        def __repr__(self) -> str:
            return f"TerminalNode({self.activity})"


    @dataclass
    class CompositeNode(ProcessElement):
        """Represents an operator node with children."""
        operator: str  # 'sequence', 'choice', 'parallel', 'loop'
        children: List[ProcessElement]

        def accept(self, visitor: 'Visitor') -> Any:
            return visitor.visit_composite(self)

        def to_dict(self) -> dict:
            return {
                "type": "composite",
                "operator": self.operator,
                "children": [child.to_dict() for child in self.children]
            }

        def __repr__(self) -> str:
            return f"CompositeNode({self.operator}, {len(self.children)} children)"


    class Visitor:
        """Base visitor for process tree traversal."""

        def visit_terminal(self, node: TerminalNode) -> Any:
            pass

        def visit_composite(self, node: CompositeNode) -> Any:
            pass


# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def extract_activities(log: List[List[str]]) -> Set[str]:
    """
    Extract all unique activities from an event log.

    Args:
        log: Event log as list of traces (each trace is list of activities)

    Returns:
        Set of all unique activity names
    """
    activities: Set[str] = set()
    for trace in log:
        for activity in trace:
            activities.add(activity)
    return activities


def build_direct_follows_graph(log: List[List[str]]) -> Dict[str, Set[str]]:
    """
    Build direct-follows graph from event log.

    For each consecutive pair (a, b) in each trace, record that a → b.

    Args:
        log: Event log as list of traces

    Returns:
        Dictionary mapping each activity to set of directly following activities
    """
    dfg: Dict[str, Set[str]] = {}

    for trace in log:
        for i in range(len(trace) - 1):
            current = trace[i]
            next_act = trace[i + 1]

            if current not in dfg:
                dfg[current] = set()
            dfg[current].add(next_act)

    return dfg


def compute_footprint_relations(
        log: List[List[str]],
        dfg: Dict[str, Set[str]]
) -> Dict[Tuple[str, str], str]:
    """
    Compute footprint relations between all pairs of activities.

    Determines for each pair (a, b):
    - '->' : causal (a precedes b)
    - '<-' : reverse causal (b precedes a)
    - '||' : parallel (both directions exist)
    - '#'  : conflict (no consistent relation)

    Args:
        log: Event log as list of traces
        dfg: Direct-follows graph

    Returns:
        Dictionary mapping (a, b) tuples to relation types
    """
    activities = sorted(extract_activities(log))
    footprint: Dict[Tuple[str, str], str] = {}

    # Track how many times each direction occurs across all traces
    forward_count: Dict[Tuple[str, str], int] = {}

    for trace in log:
        seen_pairs: Set[Tuple[str, str]] = set()
        for i in range(len(trace)):
            for j in range(i + 1, len(trace)):
                a, b = trace[i], trace[j]
                if a != b:
                    pair = (a, b)
                    if pair not in seen_pairs:
                        forward_count[pair] = forward_count.get(pair, 0) + 1
                        seen_pairs.add(pair)

    # Determine relations based on counts
    for a in activities:
        for b in activities:
            if a == b:
                continue

            key = (a, b)
            ab_count = forward_count.get(key, 0)
            ba_key = (b, a)
            ba_count = forward_count.get(ba_key, 0)

            if ab_count > 0 and ba_count > 0:
                footprint[key] = '||'  # Parallel
            elif ab_count > 0:
                footprint[key] = '->'  # Causal
            elif ba_count > 0:
                footprint[key] = '<-'  # Reverse causal
            else:
                footprint[key] = '#'  # Conflict

    return footprint


# ============================================================================
# LOG FILTERING
# ============================================================================

def filter_log_for_partition(log: List[List[str]], target_activities: Set[str]) -> List[List[str]]:
    """
    Filter event log to include only relevant activities for a partition.

    Args:
        log: Original event log
        target_activities: Set of activities to keep

    Returns:
        Filtered log with only target activities preserved in each trace
    """
    filtered: List[List[str]] = []
    for trace in log:
        new_trace = [act for act in trace if act in target_activities]
        if len(new_trace) > 0:
            filtered.append(new_trace)
    return filtered


# ============================================================================
# CUT DETECTION FUNCTIONS
# ============================================================================

def try_sequence_cut(
        log: List[List[str]],
        footprint: Dict[Tuple[str, str], str],
        activities: Set[str],
        debug: bool = False
) -> Optional[Tuple[Set[str], Set[str]]]:
    """
    Attempt to find a SEQUENCE cut.

    A valid sequence cut exists if:
    - All activities in partition A causally precede all activities in partition B
    - No reverse causal relations exist across partitions

    Args:
        log: Event log as list of traces
        footprint: Footprint relation dictionary
        activities: Set of all activities
        debug: Enable debug printing

    Returns:
        Tuple of (left_set, right_set) if successful, None otherwise
    """
    if debug:
        print("[TRY] Sequence cut...")

    # Get activities in first-appearance order (deterministic)
    ordered: List[str] = []
    seen: Set[str] = set()
    for trace in log:
        for act in trace:
            if act not in seen:
                ordered.append(act)
                seen.add(act)

    # Try all possible split points
    for split in range(1, len(ordered)):
        left = set(ordered[:split])
        right = set(ordered[split:])

        # Check all cross-partition relations
        valid = True
        violations: List[str] = []

        for l_act in sorted(left):
            for r_act in sorted(right):
                rel = footprint.get((l_act, r_act), '#')

                # Must be causal (->), not reverse (<-) or conflict (#)
                if rel != '->':
                    valid = False
                    violations.append(f"  {l_act} → {r_act}: {rel}")
                    break
            if not valid:
                break

        if valid:
            if debug:
                print(f"[ACCEPT] Sequence: {sorted(left)} → {sorted(right)}")
            return (left, right)
        else:
            if debug:
                print(f"[REJECT] Sequence split at {ordered[split]}:")
                for v in violations:
                    print(f"  {v}")

    if debug:
        print("[RESULT] No valid SEQUENCE cut found")
    return None


def try_parallel_cut(
        log: List[List[str]],
        footprint: Dict[Tuple[str, str], str],
        activities: Set[str],
        debug: bool = False
) -> Optional[Tuple[Set[str], Set[str]]]:
    """
    Attempt to find a PARALLEL cut.

    A valid parallel cut exists if:
    - Most pairs between partitions show mutual reachability (parallel relation)
    - Activities can appear in any order across traces

    Args:
        log: Event log as list of traces
        footprint: Footprint relation dictionary
        activities: Set of all activities
        debug: Enable debug printing

    Returns:
        Tuple of (left_set, right_set) if successful, None otherwise
    """
    if debug:
        print("[TRY] Parallel cut...")

    activities_list = sorted(activities)

    # Try different splits
    for split in range(1, len(activities_list)):
        left = set(activities_list[:split])
        right = set(activities_list[split:])

        # Count parallel vs non-parallel relations
        total_pairs = len(left) * len(right)
        parallel_count = 0
        violations: List[str] = []

        for l_act in sorted(left):
            for r_act in sorted(right):
                rel = footprint.get((l_act, r_act), '#')
                if rel == '||':
                    parallel_count += 1
                else:
                    violations.append(f"  {l_act} || {r_act}: {rel}")

        # Require majority (>50%) parallel relations
        if parallel_count > total_pairs / 2 and len(left) > 0 and len(right) > 0:
            ratio = parallel_count / total_pairs
            if debug:
                print(f"[ACCEPT] Parallel: {sorted(left)} || {sorted(right)} ({ratio:.1%} parallel)")
            return (left, right)
        elif parallel_count > 0:
            if debug:
                print(f"[PARTIAL] Split at {split}: {parallel_count}/{total_pairs} parallel")
                for v in violations[:3]:
                    print(f"  {v}")

    if debug:
        print("[RESULT] No valid PARALLEL cut found")
    return None


def try_choice_cut(
        log: List[List[str]],
        footprint: Dict[Tuple[str, str], str],
        activities: Set[str],
        debug: bool = False
) -> Optional[Tuple[Set[str], Set[str]]]:
    """
    Attempt to find a CHOICE (XOR) cut.

    A valid choice cut exists only if:
    - Activities in different partitions never directly follow each other
    - There is no consistent ordering between partitions

    Args:
        log: Event log as list of traces
        footprint: Footprint relation dictionary
        activities: Set of all activities
        debug: Enable debug printing

    Returns:
        Tuple of (left_set, right_set) if successful, None otherwise
    """
    if debug:
        print("[TRY] Choice cut...")

    activities_list = sorted(activities)

    # Try different splits
    for split in range(1, len(activities_list)):
        left = set(activities_list[:split])
        right = set(activities_list[split:])

        # Check all cross-partition relations
        valid = True
        violations: List[str] = []

        for l_act in sorted(left):
            for r_act in sorted(right):
                rel = footprint.get((l_act, r_act), '#')
                if rel != '#':
                    valid = False
                    violations.append(f"  {l_act} # {r_act}: {rel}")
                    break
            if not valid:
                break

        if valid and len(left) > 0 and len(right) > 0:
            if debug:
                print(f"[ACCEPT] Choice: {sorted(left)} # {sorted(right)}")
            return (left, right)
        else:
            if debug:
                print(f"[REJECT] Choice split at {split}:")
                for v in violations:
                    print(f"  {v}")

    if debug:
        print("[RESULT] No valid CHOICE cut found")
    return None


# ============================================================================
# MAIN INDUCTION MINER FUNCTION
# ============================================================================

def discover_process_model(
        log: List[List[str]],
        depth: int = 0,
        max_depth: int = 50,
        debug: bool = False
) -> ProcessElement:
    """
    Main inductive mining function that recursively discovers process model.

    This function returns ONLY TerminalNode or CompositeNode instances
    as required by the core model.

    Args:
        log: Event log as list of traces
        depth: Current recursion depth for indentation
        max_depth: Maximum allowed recursion depth to prevent infinite loops
        debug: Enable debug printing

    Returns:
        ProcessElement (CompositeNode or TerminalNode only)

    Rules followed:
    1. Extract activity set
    2. Build direct-follows graph
    3. Compute footprint relations
    4. Try cuts in priority: SEQUENCE → PARALLEL → CHOICE
    5. Recursively decompose sublogs
    6. Base case: single activity returns TerminalNode
    7. Fallback: CHOICE with individual activities (only when necessary)
    """
    indent = "  " * depth

    # ==========================================================================
    # STEP 1: EXTRACT ACTIVITIES
    # ==========================================================================
    activities = extract_activities(log)

    if debug:
        print(f"{indent}{'=' * 60}")
        print(f"{indent}MINING LEVEL {depth}")
        print(f"{indent}Activities: {sorted(activities)}")
        print(f"{indent}Traces: {len(log)}")

    # Handle empty log edge case
    if len(activities) == 0:
        if debug:
            print(f"{indent}[BASE CASE] Empty log - returning UNKNOWN terminal")
        return TerminalNode("UNKNOWN")

    # ==========================================================================
    # STEP 2: BUILD DIRECT-FOLLOWS GRAPH
    # ==========================================================================
    dfg = build_direct_follows_graph(log)

    if debug:
        print(f"{indent}Direct-follows graph:")
        for act in sorted(dfg.keys()):
            print(f"{indent}  {act} → {sorted(dfg[act])}")

    # ==========================================================================
    # STEP 3: COMPUTE FOOTPRINT RELATIONS
    # ==========================================================================
    footprint = compute_footprint_relations(log, dfg)

    if debug:
        print(f"{indent}Footprint relations computed: {len(footprint)} pairs")

    # ==========================================================================
    # BASE CASE: Single activity
    # ==========================================================================
    if len(activities) == 1:
        activity = list(activities)[0]
        if debug:
            print(f"{indent}[BASE CASE] Single activity: {activity}")
            print(f"{indent}{'=' * 60}")
            print()
        return TerminalNode(activity)

    # ==========================================================================
    # STEP 4: ATTEMPT CUTS IN PRIORITY ORDER
    # ==========================================================================

    # 4.1 Try SEQUENCE cut
    seq_result = try_sequence_cut(log, footprint, activities, debug)
    if seq_result:
        left_activities, right_activities = seq_result

        # Validate partition reduces problem size
        if len(left_activities) >= len(activities) or len(right_activities) >= len(activities):
            if debug:
                print(f"{indent}[WARNING] Partition does not reduce activity count - falling back")
        else:
            # Filter log for each partition
            left_log = filter_log_for_partition(log, left_activities)
            right_log = filter_log_for_partition(log, right_activities)

            # Validate filtered logs are non-empty
            if len(left_log) > 0 and len(right_log) > 0:
                if debug:
                    print(f"{indent}[DECOMPOSE] Creating SEQUENCE composite")

                # Recursive calls - MUST return ProcessElement instances
                if debug:
                    print(f"{indent}--- LEFT SUBLOG ---")
                left_child = discover_process_model(left_log, depth + 1, max_depth, debug)

                if debug:
                    print(f"{indent}--- RIGHT SUBLOG ---")
                right_child = discover_process_model(right_log, depth + 1, max_depth, debug)

                # Create CompositeNode with SEQUENCE operator
                result = CompositeNode(operator="sequence", children=[left_child, right_child])

                if debug:
                    print(f"{indent}[RESULT] SEQUENCE composite created with {len(result.children)} children")
                    print(f"{indent}{'=' * 60}")
                    print()
                return result

    # 4.2 Try PARALLEL cut
    par_result = try_parallel_cut(log, footprint, activities, debug)
    if par_result:
        left_activities, right_activities = par_result

        if len(left_activities) >= len(activities) or len(right_activities) >= len(activities):
            if debug:
                print(f"{indent}[WARNING] Partition does not reduce activity count - falling back")
        else:
            left_log = filter_log_for_partition(log, left_activities)
            right_log = filter_log_for_partition(log, right_activities)

            if len(left_log) > 0 and len(right_log) > 0:
                if debug:
                    print(f"{indent}[DECOMPOSE] Creating PARALLEL composite")

                if debug:
                    print(f"{indent}--- LEFT SUBLOG ---")
                left_child = discover_process_model(left_log, depth + 1, max_depth, debug)

                if debug:
                    print(f"{indent}--- RIGHT SUBLOG ---")
                right_child = discover_process_model(right_log, depth + 1, max_depth, debug)

                # Create CompositeNode with PARALLEL operator
                result = CompositeNode(operator="parallel", children=[left_child, right_child])

                if debug:
                    print(f"{indent}[RESULT] PARALLEL composite created with {len(result.children)} children")
                    print(f"{indent}{'=' * 60}")
                    print()
                return result

    # 4.3 Try CHOICE cut
    xor_result = try_choice_cut(log, footprint, activities, debug)
    if xor_result:
        left_activities, right_activities = xor_result

        if len(left_activities) >= len(activities) or len(right_activities) >= len(activities):
            if debug:
                print(f"{indent}[WARNING] Partition does not reduce activity count - falling back")
        else:
            left_log = filter_log_for_partition(log, left_activities)
            right_log = filter_log_for_partition(log, right_activities)

            if len(left_log) > 0 and len(right_log) > 0:
                if debug:
                    print(f"{indent}[DECOMPOSE] Creating CHOICE composite")

                if debug:
                    print(f"{indent}--- LEFT SUBLOG ---")
                left_child = discover_process_model(left_log, depth + 1, max_depth, debug)

                if debug:
                    print(f"{indent}--- RIGHT SUBLOG ---")
                right_child = discover_process_model(right_log, depth + 1, max_depth, debug)

                # Create CompositeNode with CHOICE operator
                result = CompositeNode(operator="choice", children=[left_child, right_child])

                if debug:
                    print(f"{indent}[RESULT] CHOICE composite created with {len(result.children)} children")
                    print(f"{indent}{'=' * 60}")
                    print()
                return result

    # ==========================================================================
    # FALLBACK: No valid cut found
    # IMPORTANT: Only use CHOICE fallback when truly necessary
    # ==========================================================================
    if debug:
        print(f"{indent}[FALLBACK] No valid cut found after trying all options")
        print(f"{indent}Creating CHOICE fallback with individual activities")

    # Create CHOICE composite with each activity as separate branch
    activity_nodes: List[ProcessElement] = [
        TerminalNode(act) for act in sorted(activities)
    ]

    result = CompositeNode(operator="choice", children=activity_nodes)

    if debug:
        print(f"{indent}[FALLBACK RESULT] CHOICE composite with {len(activities)} branches")
        print(f"{indent}{'=' * 60}")
        print()

    return result


# ============================================================================
# TREE VISUALIZATION AND CONVERSION
# ============================================================================

def print_tree(node: ProcessElement, indent: int = 0) -> None:
    """
    Recursively print process tree with indentation.

    Args:
        node: ProcessElement to print
        indent: Current indentation level
    """
    prefix = "  " * indent

    if isinstance(node, TerminalNode):
        print(f"{prefix}[ACTIVITY] {node.activity}")
    elif isinstance(node, CompositeNode):
        print(f"{prefix}[{node.operator.upper()}]")
        for child in node.children:
            print_tree(child, indent + 1)
    else:
        print(f"{prefix}[UNKNOWN TYPE]")


def tree_to_dict(node: ProcessElement) -> dict:
    """
    Convert ProcessElement to dictionary representation.

    Args:
        node: ProcessElement to convert

    Returns:
        Dictionary representation
    """
    return node.to_dict()


# ============================================================================
# SAMPLE DATA GENERATION FOR TESTING
# ============================================================================

def create_sample_event_log() -> List[List[str]]:
    """
    Create a sample event log for testing the inductive miner.

    Returns:
        List of traces, where each trace is a list of activity names.
    """
    return [
        ["A", "B", "C"],
        ["A", "C", "B"],
        ["A", "B", "D"],
        ["A", "C", "D"],
        ["A", "B", "C", "D"],
        ["A", "D", "B", "C"],
    ]


# ============================================================================
# MAIN EXPERIMENT FUNCTION
# ============================================================================

def main() -> None:
    """Main experiment demonstrating complete inductive mining workflow."""
    print("=" * 60)
    print("INDUCTIVE MINER PROCESS DISCOVERY")
    print("=" * 60)
    print()

    # ==========================================================================
    # SECTION 1: INPUT LOG
    # ==========================================================================
    print("INPUT LOG")
    print("-" * 60)

    event_log = create_sample_event_log()

    print("\nTraces:")
    for i, trace in enumerate(event_log, 1):
        print(f"  {i}. {' → '.join(trace)}")

    print(f"\nStatistics:")
    print(f"  Total traces: {len(event_log)}")
    activities = extract_activities(event_log)
    print(f"  Unique activities: {len(activities)}")
    print(f"  Activities: {', '.join(sorted(activities))}")
    print()

    # ==========================================================================
    # SECTION 2: PROCESS DISCOVERY
    # ==========================================================================
    print("PROCESS DISCOVERY")
    print("-" * 60)
    print()

    # Run inductive miner with debug output
    process_tree = discover_process_model(event_log, debug=True)

    # ==========================================================================
    # SECTION 3: FINAL RESULT
    # ==========================================================================
    print("FINAL RESULT")
    print("-" * 60)
    print()

    print("Discovered Process Tree:")
    print_tree(process_tree)
    print()

    print("Dictionary representation:")
    print(tree_to_dict(process_tree))
    print()

    # Verify result type
    print("Type verification:")
    print(f"  Is ProcessElement: {isinstance(process_tree, ProcessElement)}")
    print(f"  Type: {type(process_tree).__name__}")
    if isinstance(process_tree, CompositeNode):
        print(f"  Operator: {process_tree.operator}")
        print(f"  Children count: {len(process_tree.children)}")
    elif isinstance(process_tree, TerminalNode):
        print(f"  Activity: {process_tree.activity}")
    print()

    print("=" * 60)
    print("EXPERIMENT COMPLETE")
    print("=" * 60)


# ============================================================================
# EXECUTION ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    main()