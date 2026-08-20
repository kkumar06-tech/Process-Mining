import pm4py
import pandas as pd
from pm4py.objects.log.importer.xes import importer as xes_importer


def load_bpi_event_log(file_path: str) -> pd.DataFrame:
    """
    Loads a BPI event log file (XES format) and converts it to a pandas DataFrame.

    Parameters:
        file_path (str): Path to the XES event log file.

    Returns:
        pd.DataFrame: Cleaned DataFrame with columns: case_id, activity, timestamp.
                      The timestamp column is converted to datetime, invalid rows are removed,
                      and events are strictly ordered by case_id and timestamp.
    """
    # Read the XES log file using the standard Python importer (avoids rust/polars dependencies)
    log = xes_importer.apply(file_path)

    # Convert the event log to a pandas DataFrame
    df = pm4py.convert_to_dataframe(log)

    # Ensure the required columns exist and are named correctly
    # pm4py typically uses 'case:concept:name' for case_id, 'concept:name' for activity, and 'time:timestamp' for timestamp
    column_mapping = {
        'case:concept:name': 'case_id',
        'concept:name': 'activity',
        'time:timestamp': 'timestamp'
    }

    # Rename columns if they exist in the dataframe
    df = df.rename(columns={k: v for k, v in column_mapping.items() if k in df.columns})

    # Select only the required columns
    required_columns = ['case_id', 'activity', 'timestamp']

    # Check if all required columns are present
    missing_cols = [col for col in required_columns if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing required columns in the event log: {missing_cols}")

    df = df[required_columns]

    # Remove rows with missing case_id or activity
    df = df.dropna(subset=['case_id', 'activity'])

    # 1. Ensure `timestamp` column is properly converted to `datetime` type
    # This handles cases where the conversion might leave it as an object/string
    df['timestamp'] = pd.to_datetime(df['timestamp'], errors='coerce')

    # Keep only valid timestamps (drop rows where conversion failed resulting in NaT)
    df = df.dropna(subset=['timestamp'])

    # 2. Sort the DataFrame by `case_id` and `timestamp` to ensure strict ordering within each case
    # Using sort_values guarantees that events within the same case_id are ordered chronologically
    df = df.sort_values(by=['case_id', 'timestamp']).reset_index(drop=True)

    return df