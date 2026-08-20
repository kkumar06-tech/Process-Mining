import pandas as pd
from collections import defaultdict
from typing import Dict, Tuple


def compute_directly_follows_graph(event_log_df: pd.DataFrame) -> Dict[Tuple[str, str], int]:
    """
    Compute the directly-follows graph (DFG) from an event log.

    Parameters:
    -----------
    event_log_df : pandas.DataFrame
        Event log with at least columns: 'case_id', 'activity', 'timestamp'

    Returns:
    --------
    dict
        Dictionary {(A, B): frequency} representing direct follows relationships

    Example:
    --------
    >>> log = pd.DataFrame({
    ...     'case_id': ['C1', 'C1', 'C1', 'C2', 'C2'],
    ...     'activity': ['A', 'B', 'C', 'A', 'B'],
    ...     'timestamp': [1, 2, 3, 1, 2]
    ... })
    >>> compute_directly_follows_graph(log)
    {('A', 'B'): 2, ('B', 'C'): 1}
    """
    # Validate input
    if event_log_df.empty:
        return {}

    required_columns = {'case_id', 'activity', 'timestamp'}
    if not required_columns.issubset(event_log_df.columns):
        missing = required_columns - set(event_log_df.columns)
        raise ValueError(f"Missing required columns: {missing}")

    # Initialize dictionary to count transitions
    dfg = defaultdict(int)

    # Filter out rows with missing critical values
    clean_log = event_log_df.dropna(subset=['case_id', 'activity', 'timestamp'])

    if clean_log.empty:
        return {}

    # Group by case_id
    for case_id, group in clean_log.groupby('case_id'):
        # Sort by timestamp within each case
        sorted_group = group.sort_values('timestamp')

        # Get activity sequence
        activities = sorted_group['activity'].tolist()

        # Count direct follows (skip single-activity cases)
        for i in range(len(activities) - 1):
            transition = (activities[i], activities[i + 1])
            dfg[transition] += 1

    return dict(dfg)


# Alternative implementation using vectorized operations (more efficient for large logs)
def compute_directly_follows_graph_vectorized(event_log_df: pd.DataFrame) -> Dict[Tuple[str, str], int]:
    """
    Vectorized implementation of DFG computation (faster for large datasets).
    """
    if event_log_df.empty:
        return {}

    required_columns = {'case_id', 'activity', 'timestamp'}
    if not required_columns.issubset(event_log_df.columns):
        missing = required_columns - set(event_log_df.columns)
        raise ValueError(f"Missing required columns: {missing}")

    # Clean data
    clean_log = event_log_df.dropna(subset=['case_id', 'activity', 'timestamp']).copy()

    if clean_log.empty:
        return {}

    # Sort by case_id and timestamp
    clean_log = clean_log.sort_values(['case_id', 'timestamp'])

    # Create next activity column within each case
    clean_log['next_activity'] = clean_log.groupby('case_id')['activity'].shift(-1)

    # Remove last row of each case (no successor)
    valid_transitions = clean_log.dropna(subset=['next_activity'])

    # Count transitions
    transition_counts = valid_transitions.groupby(['activity', 'next_activity']).size()

    # Convert to dictionary with tuple keys
    return {(row[0], row[1]): row[2]
            for row in transition_counts.items()}


# Example usage and test
if __name__ == "__main__":
    # Sample event log
    sample_log = pd.DataFrame({
        'case_id': ['C1', 'C1', 'C1', 'C2', 'C2', 'C2', 'C3'],
        'activity': ['Register', 'Payment', 'Ship', 'Register', 'Payment', 'Review', 'Register'],
        'timestamp': [100, 200, 300, 150, 250, 350, 400]
    })

    print("Event Log:")
    print(sample_log)
    print("\nDirectly-Follows Graph:")
    dfg = compute_directly_follows_graph(sample_log)
    print(dfg)

    # Verify with vectorized version
    dfg_vectorized = compute_directly_follows_graph_vectorized(sample_log)
    print("\nVectorized DFG:")
    print(dfg_vectorized)